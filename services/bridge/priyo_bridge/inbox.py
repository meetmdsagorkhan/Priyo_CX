"""Scoped agent desk over native records; never a second ticket database."""
import hashlib
import html as html_lib
import json
import re
from html.parser import HTMLParser
from typing import Literal
from uuid import UUID
from datetime import datetime, timezone
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field
from .attachments import MAX_DOWNLOAD_BYTES, MAX_FILES, Upload, download_headers, prepare_uploads, scan, scanner_configured, scanner_status
from .ingress_scan import gate_native_delivery
from sqlalchemy.exc import IntegrityError
from .native import identity, mutation
from .domain import StrictModel
from .knowledge_visibility import effective_visibility
from .db import NativeAction, WorkspaceRecord
from .delivery import channel_delivery
from .ticket_conflicts import (
    acquire_bridge_lock, already_in_desired_state, assess_stale_change,
    conflict_payload, post_write_mismatches,
    raise_conflict, record_conflict, same_instant, ticket_write_lock,
)

router=APIRouter(prefix='/cx/desk')

TICKET_SOURCES={
    'email':('email',), 'whatsapp':('whatsapp message',),
    'facebook':('facebook feed post','facebook feed comment'),
    'messenger':('facebook direct-message',), 'instagram':('instagram direct-message',),
    'telegram':('telegram personal-message',),
    # Agent/note-created tickets: HQ workload bucket only, never a UI filter
    # (the source Literal below does not accept 'team').
    'team':('note',),
    'sms':('sms',), 'phone':('phone',), 'web':('web',),
    'x':('twitter status','twitter direct-message'),
    'chat':('chat',), 'api':('api message',),
}



def result(response, expected=(200,)):
    if response.status_code in (401,403,404):
        raise HTTPException(response.status_code,'The support record is unavailable or your access has changed.')
    if response.status_code not in expected:
        raise HTTPException(503,'The support service could not complete this request. Refresh and try again.')
    try:
        return response.json()
    except ValueError:
        # Empty/malformed native body: fail closed like any other
        # unusable native answer, never a 500 (assignment eligibility
        # with metadata=None must stay a 503 with no write).
        raise HTTPException(503,'The support service could not complete this request. Refresh and try again.') from None


class PlainText(HTMLParser):
    """HTML to display text keeping paragraphs and list structure (D38):
    numbered items keep their numbers, bullets keep a bullet."""
    def __init__(self):super().__init__();self.parts=[];self.hidden=0;self.lists=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'):self.hidden+=1;return
        if self.hidden:return
        if tag in ('ol','ul'):self.lists.append([tag,0]);self.parts.append('\n')
        elif tag=='li':
            self.parts.append('\n')
            if self.lists and self.lists[-1][0]=='ol':
                self.lists[-1][1]+=1;self.parts.append(f"{self.lists[-1][1]}. ")
            elif self.lists:self.parts.append('• ')
        elif tag=='br':self.parts.append('\n')
        elif tag in ('p','div','blockquote'):self.parts.append('\n\n')
    def handle_endtag(self,tag):
        if tag in ('script','style'):self.hidden=max(0,self.hidden-1);return
        if self.hidden:return
        if tag in ('ol','ul') and self.lists:self.lists.pop();self.parts.append('\n')
        elif tag in ('p','div','blockquote'):self.parts.append('\n\n')
    def handle_data(self,data):
        if not self.hidden:self.parts.append(data)


def body_text(article):
    body=article.get('body') or ''
    if 'html' not in (article.get('content_type') or ''):return body
    parser=PlainText();parser.feed(body);return re.sub(r'\n{3,}','\n\n',''.join(parser.parts)).strip()


# Rich-text composer (tickets core): only these tags survive into a
# stored article. Everything else is dropped, its text kept; script
# and style content is dropped entirely. Links keep only http, https
# and mailto targets. There is no other HTML path into a message.
ALLOWED_HTML_TAGS={'b','strong','i','em','u','s','strike','ul','ol','li','p','br','blockquote','a'}
VOID_HTML_TAGS={'br'}

class SafeHtml(HTMLParser):
    def __init__(self):super().__init__();self.parts=[];self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'):self.hidden+=1;return
        if self.hidden or tag not in ALLOWED_HTML_TAGS:return
        if tag=='a':
            href=dict(attrs).get('href','')
            if not isinstance(href,str) or not re.match(r'^(https?://|mailto:)',href.strip()):
                self.parts.append('<a>');return
            self.parts.append('<a href="'+html_lib.escape(href.strip(),quote=True)+'">');return
        self.parts.append('<'+tag+'>')
    def handle_endtag(self,tag):
        if tag in ('script','style'):self.hidden=max(0,self.hidden-1);return
        if self.hidden or tag not in ALLOWED_HTML_TAGS or tag in VOID_HTML_TAGS:return
        self.parts.append('</'+tag+'>')
    def handle_data(self,data):
        if not self.hidden:self.parts.append(html_lib.escape(data))


def sanitize_html_body(body):
    parser=SafeHtml();parser.feed(body or '');parser.close();return ''.join(parser.parts).strip()


def person_name(row):return ' '.join(filter(None,[row.get('firstname'),row.get('lastname')])) or row.get('login','Customer')


def ticket_summary(row, fields=None):
    summary={key:row.get(key) for key in ('id','number','title','group_id','owner_id','customer_id','state_id','priority_id','state','state_type','priority','group','owner','customer','created_at','updated_at','escalation_at','pending_time',
                                     # list cards and table columns: where the ticket came from and who spoke last
                                     'create_article_type','last_contact_customer_at','last_contact_agent_at','merged_into_id')}
    if fields is not None:
        summary['fields']=fields
    return summary


def checked(user,id,write=False):
    ticket=user.ticket(id);user.group(ticket['group_id'],write);return ticket


@router.get('/live-chat')
def live_chat_options(request: Request, user=Depends(identity)):
    if 'chat.agent' not in user.permissions:
        raise HTTPException(403, 'Your account needs native chat agent permission to use live chat.')
    if request.app.state.config.core_backend == 'local':
        # Priyo's own core: website chat is switched on in Setup › Channels › Website chat.
        from .core import config as tunables
        with request.app.state.sessions() as db:
            return {'enabled': tunables.get(db, 'livechat_enabled') is True, 'websocket_path': '/ws',
                    'setup': '#setup/channels'}
    native = result(user.client.get('/api/v1/signshow'))
    config = native.get('config', {}) if isinstance(native, dict) else {}
    return {'enabled': config.get('chat') is True, 'websocket_path': '/ws'}


def ticket_filter_assets(user):
    payload=result(user.client.get('/api/v1/signshow'))
    assets=payload.get('assets') if isinstance(payload,dict) else None
    if not isinstance(assets,dict):raise HTTPException(503,'Could not read native ticket filter metadata.')
    return assets


def queue_conditions(user,source,view,assets=None):
    # SQL search does not interpret Lucene field syntax. Native structured
    # selectors work with both database and indexed search. Resolve IDs from
    # the current session assets instead of assuming seed IDs.
    if assets is None:assets=ticket_filter_assets(user)
    def rows(name):
        data=assets.get(name)
        if not isinstance(data,(dict,list)):raise HTTPException(503,'Native ticket filter metadata is unavailable.')
        values=list(data.values()) if isinstance(data,dict) else data
        if any(not isinstance(row,dict) or type(row.get('id')) is not int or row['id']<=0 for row in values):
            raise HTTPException(503,'Native ticket filter metadata is invalid.')
        return values
    conditions={}
    if source:
        ids=[row['id'] for row in rows('TicketArticleType') if row.get('name') in TICKET_SOURCES[source]]
        if not ids:return None
        conditions['create_article_type_id']=ids
    if view:
        # 'all' is every live ticket: merged-away tickets are excluded (D50),
        # as are recycled ones (the core search never returns those).
        wanted=('closed',) if view=='closed' else ('pending','pending reminder','pending action') if view=='pending' else ('new','open','pending','pending reminder','pending action') if view=='mine' else ('new','open','pending','pending reminder','pending action','pending close','closed') if view=='all' else ('new','open')
        type_ids={row['id'] for row in rows('TicketStateType') if row.get('name') in wanted}
        states=[row['id'] for row in rows('TicketState') if row.get('state_type_id') in type_ids]
        if not states:return None
        conditions['state_id']=states
    return conditions


def sort_queue_page(items, sort, sort_dir, overlays=None):
    """Page-local re-sort for sorts native search cannot express.

    'due_date' orders by the bridge overlay's due date (undated last);
    'waiting' orders by waiting time — waiting means the native state
    type is not closed, measured from creation (see
    chartMath.oldestWaitingMs) — with closed tickets last in both
    directions. The closed-last sort is stable, so the created order
    survives inside each group.
    """
    if sort == 'due_date':
        def due_key(row):
            due = (overlays.get(row.get('id')) or {}).get('due_date') if overlays else None
            return (due is None, due or '')
        items.sort(key=due_key, reverse=(sort_dir == 'desc'))
    elif sort == 'waiting':
        items.sort(key=lambda row: row.get('created_at') or '', reverse=(sort_dir == 'desc'))
        items.sort(key=lambda row: (row.get('state_type') or '').lower() == 'closed')
    return items


def queue_parameters(user,view='all',q='',page=1,source=None,customer_id=None,group_id=None,assets=None,sort='updated',sort_dir='desc'):
    conditions=queue_conditions(user,source,view,assets)
    if conditions is None:return None
    for field,value in (('owner_id',user.id if view=='mine' else 1 if view=='unassigned' else None),('priority_id',[3,4] if view=='high_priority' else None),('customer_id',customer_id),('group_id',group_id)):
        if value is not None:conditions[field]=value if isinstance(value,list) else [value]
    exact_id=re.fullmatch(r'id:([1-9][0-9]{0,17})',q.strip())
    if exact_id:
        conditions['id']=[int(exact_id[1])]
        q=''
    # 'due_date' and 'waiting' sorts are page-local (due dates live in
    # the bridge overlay, waiting time is derived from the native state
    # type; both are applied in tickets()).
    sort_by='created_at' if sort in ('created','waiting') else 'updated_at'
    params={'query':q or '*','page':page,'per_page':30,'expand':'true','sort_by':sort_by,'order_by':'asc' if sort_dir=='asc' else 'desc'}
    for field,values in conditions.items():
        params['condition[ticket.'+field+'][operator]']='is'
        params['condition[ticket.'+field+'][value][]']=[str(value) for value in values]
    return params


@router.get('/tickets')
def tickets(request:Request,q:str=Query(default='',max_length=200),view:Literal['open','pending','mine','unassigned','high_priority','closed','all']='open',page:int=Query(default=1,ge=1,le=10000),customer_id:int|None=Query(default=None,ge=1),group_id:int|None=Query(default=None,ge=1),source:Literal['email','whatsapp','facebook','messenger','instagram','telegram','sms','phone','web','widget','x','chat','api']|None=None,sort:Literal['updated','created','due_date','waiting']='updated',sort_dir:Literal['asc','desc']='desc',tag:str|None=Query(default=None,max_length=40),team:str|None=Query(default=None,pattern=r'^(mine|[0-9a-f]{32})$'),user=Depends(identity)):
    # Native search owns authorization, ranking and server-side pagination.
    from .ticket_actions import read_markers, spam_flags
    from .ticket_fields import normalize_tag, tag_ticket_ids, ticket_field_overlays
    if group_id:user.group(group_id)
    if source=='widget':
        # Widget tickets keep the 'web' article channel (the desk public-reply
        # path keys off it); their source is the 'widget' tag + fields.source
        # (portal_create.create_guest_ticket), so filter by that tag.
        source=None;tag=tag or 'widget'
    if tag and request.app.state.config.core_backend=='local':
        # The core searches by label (tag:name), so every page holds labelled tickets, not just those on page one.
        try:q=(q+' tag:'+normalize_tag(tag)).strip()
        except ValueError as error:raise HTTPException(422,str(error)) from None
    params=queue_parameters(user,view,q,page,source,customer_id,group_id,sort=sort,sort_dir=sort_dir)
    if params is None:return {'items':[],'next_page':None}
    team_groups=None
    if team:  # round 2.11: tickets now given to my teams (or one team)
        with request.app.state.sessions() as db:
            ids,team_groups=team_ticket_ids(db,user.id,team)
        key='condition[ticket.id][value][]'
        if key in params:ids=[i for i in ids if str(i) in params[key]]
        if not ids:return {'items':[],'next_page':None}
        params['condition[ticket.id][operator]']='is';params[key]=[str(i) for i in ids]
    data=result(user.client.get('/api/v1/tickets/search',params=params))
    if not isinstance(data,list):raise HTTPException(503,'Unexpected native ticket search response.')
    items=[]
    for row in data:
        if set(user.groups.get(row.get('group_id'),[])).intersection({'read','change','full'}):items.append(row)
    if team_groups is not None:  # a ticket moved to another department since has no team
        items=[row for row in items if team_groups.get(row.get('id'))==row.get('group_id')]
    with request.app.state.sessions() as db:
        if tag:
            try:tagged_ids=set(tag_ticket_ids(db,normalize_tag(tag),limit=500))
            except ValueError as error:raise HTTPException(422,str(error)) from None
            items=[row for row in items if row.get('id') in tagged_ids]
        overlays=ticket_field_overlays(db,[row.get('id') for row in items])
        markers=read_markers(db,[row.get('id') for row in items],user.id)
        spam=spam_flags(db,[row.get('id') for row in items])
    sort_queue_page(items, sort, sort_dir, overlays)
    summaries=[]
    for row in items:
        fields=overlays.get(row.get('id'))
        summary=ticket_summary(row,fields)
        seen=markers.get(row.get('id'))
        summary['unread']=seen is None or not same_instant(seen,row.get('updated_at'))
        summary['spam']=row.get('id') in spam
        summaries.append(summary)
    return {'items':summaries,'next_page':page+1 if len(data)==30 else None}


COUNTED_VIEWS=('open','pending','mine','unassigned','high_priority','closed','all')


@router.get('/tickets/counts')
def ticket_counts(request:Request,source:Literal['email','whatsapp','facebook','messenger','instagram','telegram','sms','phone','web','widget','x','chat','api']|None=None,group_id:int|None=Query(default=None,ge=1),user=Depends(identity)):
    """The one counts definition (D37/D58): server counts per standard view.

    The rail and the queue-health strip both read this endpoint, so they
    cannot disagree. Unassigned/high-priority count new+open only (closed,
    merged and pending are excluded by queue_conditions). A count the
    ticket service cannot give comes back as null, so the UI shows no
    number rather than a wrong one.
    """
    if group_id:user.group(group_id)
    widget_ids=None
    if source=='widget':  # see tickets(): widget source is the tag, channel stays web
        from .ticket_fields import tag_ticket_ids
        with request.app.state.sessions() as db:
            widget_ids=tag_ticket_ids(db,'widget',limit=500)
        source=None
    counts={}
    for view in COUNTED_VIEWS:
        if widget_ids is not None and not widget_ids:
            counts[view]=0;continue
        params=queue_parameters(user,view,'',1,source,None,group_id)
        if params is None:
            counts[view]=0;continue
        if widget_ids is not None:
            params['condition[ticket.id][operator]']='is'
            params['condition[ticket.id][value][]']=[str(i) for i in widget_ids]
        for key in ('page','per_page','expand','sort_by','order_by'):params.pop(key,None)
        params['only_total_count']='true'
        try:data=result(user.client.get('/api/v1/tickets/search',params=params))
        except HTTPException:
            counts[view]=None;continue
        value=data.get('total_count',data.get('tickets_count')) if isinstance(data,dict) else None
        counts[view]=value if type(value) is int and value>=0 else None
    return {'counts':counts}


MAX_TEAM_TICKETS=500


def team_ticket_ids(db,user_id,team):
    """(ticket ids, {ticket id: the team's department}) given to my teams ('mine') or to one team, newest first."""
    from sqlalchemy import select
    from .db import WorkspaceRecord
    teams={t.id:t for t in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind=='setup_teams'))
           if not (t.data or {}).get('_deleted')}
    wanted={tid for tid,t in teams.items() if user_id in ((t.data or {}).get('member_ids') or [])} if team=='mine' else ({team}&set(teams))
    if not wanted:return [],{}
    ids,groups=[],{}
    for link in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind=='ticket_teams').order_by(WorkspaceRecord.updated_at.desc())):
        team_id=(link.data or {}).get('team_id')
        if team_id in wanted and link.ticket_id and link.ticket_id not in groups:
            groups[link.ticket_id]=teams[team_id].group_id;ids.append(link.ticket_id)
            if len(ids)>=MAX_TEAM_TICKETS:break
    return ids,groups


@router.get('/options')
def options(request:Request,user=Depends(identity)):
    def rows(path):
        data=result(user.client.get('/api/v1/'+path,params={'per_page':100,'page':1,'expand':'true'}))
        if not isinstance(data,list):raise HTTPException(503,'Could not read native ticket options.')
        return data
    states=rows('ticket_states');priorities=rows('ticket_priorities')
    return {'attachment_uploads':scanner_configured(request),'attachment_scanner':scanner_status(request),'states':[{'id':r['id'],'name':r['name'],'state_type':r.get('state_type'),'selectable':r['name'] in ('new','open','pending','closed')} for r in states if r.get('active',True) and r.get('state_type') not in ('merged','removed')], 'priorities':[{'id':r['id'],'name':r['name']} for r in priorities if r.get('active',True)]}


def single_email(value):
    # Native directory values only; reject lists, display names and controls.
    return isinstance(value,str) and bool(re.fullmatch(r'[^\s@<>\x00-\x1f\x7f,;]+@[^\s@<>\x00-\x1f\x7f,;]+\.[^\s@<>\x00-\x1f\x7f,;]+',value))


def group_email(user,group_id):
    group=result(user.client.get('/api/v1/groups/'+str(group_id)))
    if not isinstance(group,dict) or group.get('active') is False:return None
    address_id=group.get('email_address_id')
    if type(address_id) is not int or address_id<=0:return None
    response=user.client.get('/api/v1/email_addresses/'+str(address_id))
    if response.status_code!=200:return None
    address=response.json()
    if not isinstance(address,dict) or address.get('active') is not True or not single_email(address.get('email')):return None
    return address['email']


def connection_email_from(request,group_id):
    """Wave 2: a live channel connection (Google/Microsoft/SendGrid/SMTP)
    is a sending identity too, even with no legacy mailbox."""
    if request.app.state.config.core_backend!='local':return None
    from .core import channel_integration
    with request.app.state.sessions() as db:
        conn=channel_integration.live_email_connection(db,group_id)
    return conn['identity'] if conn and single_email(conn['identity']) else None


@router.get('/new-ticket-email')
def new_ticket_email(request:Request,group_id:int=Query(ge=1),user=Depends(identity)):
    user.group(group_id,True)
    return {'email_from':group_email(user,group_id) or connection_email_from(request,group_id)}


class NewTicket(StrictModel):
    request_id:UUID
    title:str=Field(min_length=1,max_length=200)
    body:str=Field(min_length=1,max_length=40000)
    group_id:int=Field(gt=0,strict=True)
    customer_id:int=Field(gt=0,strict=True)
    priority_id:int=Field(default=2,gt=0,strict=True)
    # One-form creation (P0-4/D35): status and assignee chosen at creation,
    # validated in create_ticket (selectable state, eligible owner).
    state_id:int|None=Field(default=None,gt=0,strict=True)
    owner_id:int|None=Field(default=None,gt=0,strict=True)
    kind:Literal['note','phone','email']='note'
    attachments:list[Upload]=Field(default_factory=list,max_length=MAX_FILES)
    # Ticket field overlay, recorded with the ticket at creation.
    due_date:str|None=Field(default=None,max_length=60)
    classification:str|None=Field(default=None,max_length=40)
    product:str|None=Field(default=None,max_length=120)
    language:str|None=Field(default=None,max_length=10)
    tags:list[str]|None=Field(default=None,max_length=20)
    channel:str|None=Field(default=None,max_length=40)


def _create_field_error(field,message):
    # Field-level 422 in FastAPI's own shape, so the form highlights the
    # field (types.fieldErrorsFromDetail) instead of a generic failure.
    raise HTTPException(422,detail=[{'loc':['body',field],'msg':message,'type':'value_error'}])


@router.post('/tickets',dependencies=[Depends(mutation)])
def create_ticket(payload:NewTicket,request:Request,user=Depends(identity)):
    from .ticket_fields import get_ticket_fields, validate_overlay_fields, upsert_ticket_fields
    user.group(payload.group_id,True)
    customer=result(user.client.get('/api/v1/users/'+str(payload.customer_id)))
    if not customer.get('active',True):raise HTTPException(422,'Choose an active customer.')
    overlay=validate_overlay_fields({k:payload.model_dump().get(k) for k in ('due_date','classification','product','language','tags','channel') if payload.model_dump().get(k) is not None})
    # Validate the one-form fields before anything is claimed or created, so
    # a corrected retry with the same request_id still works.
    def option_rows(path):
        rows=result(user.client.get('/api/v1/'+path,params={'per_page':100,'page':1,'expand':'true'}))
        if not isinstance(rows,list):raise HTTPException(503,'Could not read native ticket options.')
        return rows
    priorities=[r for r in option_rows('ticket_priorities') if r.get('active',True)]
    if payload.priority_id not in {r['id'] for r in priorities}:
        _create_field_error('priority_id','Choose a priority for this ticket.')
    state_name=None
    if payload.state_id is not None:
        states={r['id']:r for r in option_rows('ticket_states') if r.get('active',True)}
        chosen=states.get(payload.state_id)
        if chosen is None or chosen.get('name') not in ('new','open','pending','closed'):
            _create_field_error('state_id','Choose a status: New, Open, Pending or Closed.')
        state_name=chosen['name']
    owner_id=payload.owner_id if payload.owner_id and payload.owner_id!=1 else None
    if owner_id is not None:
        from .workspace import person
        try:
            person(user,owner_id)
        except HTTPException:
            _create_field_error('owner_id','Choose an active support agent as the assignee.')
        meta=result(user.client.get('/api/v1/ticket_overview'))
        try:
            eligible=meta['form_meta']['dependencies']['group_id'][str(payload.group_id)]['owner_id']
            if not isinstance(eligible,list) or any(type(v) is not int or v<=0 for v in eligible):
                raise ValueError('Invalid native owner metadata')
        except (KeyError,TypeError,ValueError):
            raise HTTPException(503,'Could not verify department assignees. Refresh before assigning.') from None
        if owner_id not in eligible:
            _create_field_error('owner_id','Choose an active agent with full access to the selected department.')
    data={'title':payload.title,'group_id':payload.group_id,'customer_id':payload.customer_id,'priority_id':payload.priority_id,'state':state_name or 'new','article':{'subject':payload.title,'body':payload.body,'content_type':'text/plain','type':payload.kind,'sender':'Customer' if payload.kind=='phone' else 'Agent','internal':payload.kind=='note'}}
    if owner_id is not None:data['owner_id']=owner_id
    if payload.kind=='email':
        sender=group_email(user,payload.group_id)
        if not sender:raise HTTPException(422,'Choose a department with an active native email address before queuing an email.')
        if not single_email(customer.get('email')):raise HTTPException(422,'The customer needs a single valid email address before you can queue an email.')
        if any(ord(c)<32 or ord(c)==127 for c in payload.title):raise HTTPException(422,'Remove control characters from the email subject.')
        if state_name is None:data['state']='open'  # an explicit status wins over the email default
        data['article'].update(to=customer['email'],**{'from':sender})
    if payload.attachments and payload.kind=='phone':
        raise HTTPException(422,'Attachments on a new ticket require a private first note or an outgoing email.')
    files=prepare_uploads(payload.attachments)
    if files:data['article']['attachments']=[file for file, _ in files]
    fingerprint=hashlib.sha256(json.dumps({'operation':'create_ticket','data':data},sort_keys=True).encode()).hexdigest();key=str(payload.request_id)
    with request.app.state.sessions() as db:
        action=db.get(NativeAction,key)
        if action is None:
            for _, content in files:scan(request, content)
            action=NativeAction(id=key,actor_id=user.id,ticket_id=0,fingerprint=fingerprint,status='pending')
            try:db.add(action);db.commit()
            except IntegrityError:db.rollback();action=db.get(NativeAction,key)
        if action.actor_id!=user.id or action.fingerprint!=fingerprint:
            raise HTTPException(409,'This request identifier was already used for another action.')
        if action.status=='posted':
            ticket=checked(user,action.ticket_id)
            fields_saved=False
            if overlay:
                try:
                    with request.app.state.sessions.begin() as odb:
                        upsert_ticket_fields(odb,ticket_id=action.ticket_id,group_id=ticket.get('group_id') or 1,author_id=user.id,fields=overlay)
                    fields_saved=True
                except Exception:
                    fields_saved=False
            return {'ticket':ticket_summary(ticket),'duplicate':True,'delivery':'queued' if payload.kind=='email' else 'internal' if payload.kind=='note' else 'recorded','fields_saved':fields_saved}
        from sqlalchemy import update
        claim=db.execute(update(NativeAction).where(NativeAction.id==key,NativeAction.status=='pending').values(status='sending'));db.commit()
        if claim.rowcount!=1:raise HTTPException(409,'This creation request is already submitted or uncertain. Check its saved result before creating another ticket.')
        try:
            response=user.client.post('/api/v1/tickets',params={'expand':'true'},json=data)
            if response.status_code not in (200,201):
                action.status='unknown' if response.status_code>=500 else 'rejected';db.commit()
                raise HTTPException(409,'Ticket creation was not confirmed. Check the queue before starting a new request.')
            native=response.json()
            if not isinstance(native,dict) or type(native.get('id')) is not int or native['id']<=0:raise ValueError('Invalid ticket response.')
        except (httpx.HTTPError,ValueError,TypeError):
            action.status='unknown';db.commit()
            raise HTTPException(409,'The connection ended before ticket creation was confirmed. Check the queue; this request will not be resent automatically.') from None
        action.status='posted';action.ticket_id=native['id'];db.commit()
        fields_saved=True
        if overlay:
            try:
                with request.app.state.sessions.begin() as odb:
                    upsert_ticket_fields(odb,ticket_id=native['id'],group_id=native.get('group_id') or 1,author_id=user.id,fields=overlay)
            except Exception:
                fields_saved=False
        # Increment 28: automatic routing on ticket creation. Best-effort:
        # maybe_auto_route never raises, so a routing failure cannot fail
        # the creation that already succeeded. The import is deferred to
        # avoid a module cycle (auto_routing imports this module).
        from .auto_routing import maybe_auto_route
        routing = maybe_auto_route(request.app.state.sessions, user, native['id'], trigger='created')
        return {'ticket':ticket_summary(native),'duplicate':False,'delivery':'queued' if payload.kind=='email' else 'internal' if payload.kind=='note' else 'recorded','fields_saved':fields_saved,'routing':routing}



@router.get('/ticket-requests/{request_id}')
def ticket_request(request_id:UUID,request:Request,user=Depends(identity)):
    with request.app.state.sessions() as db:
        action=db.get(NativeAction,str(request_id))
        if action is None or action.actor_id!=user.id:raise HTTPException(404,'No ticket creation receipt is available for this request.')
        ticket=checked(user,action.ticket_id) if action.status=='posted' and action.ticket_id else None
        return {'status':action.status,'ticket':ticket_summary(ticket) if ticket else None}


def ticket_articles(user, id):
    articles=result(user.client.get(f'/api/v1/ticket_articles/by_ticket/{id}',params={'expand':'true'}))
    if not isinstance(articles,list) or any(not isinstance(row,dict) for row in articles):raise HTTPException(503,'Could not read the conversation.')
    return articles


# Native article type -> workspace channel key. Channel identity is
# separate from delivery state: the channel says where the article came
# from, the delivery field says what a provider receipt proved.
ARTICLE_CHANNELS={
    'email':'email','web':'web','phone':'phone','note':'note',
    'whatsapp message':'whatsapp','facebook feed post':'facebook feed post',
    'facebook feed comment':'facebook feed comment',
    'facebook direct-message':'messenger','telegram personal-message':'telegram','instagram direct-message':'instagram',
    'sms':'sms','twitter status':'twitter status','twitter direct-message':'twitter direct-message',
    'api message':'api',
}


def article_channel(article):
    return ARTICLE_CHANNELS.get(article.get('type'), article.get('type') or 'note')


def article_visibility(article):
    # Fail closed: only an explicit internal=False is public. Missing or
    # unknown visibility is private, so it can never leak to a customer.
    return 'public' if article.get('internal') is False else 'private'


def article_sort_key(article):
    from datetime import datetime, timezone
    created = article.get('created_at')
    try:
        stamp = datetime.fromisoformat(str(created).replace('Z', '+00:00')) if isinstance(created, str) else None
        if stamp is None or stamp.tzinfo is None:
            stamp = datetime.min.replace(tzinfo=timezone.utc)
    except ValueError:
        stamp = datetime.min.replace(tzinfo=timezone.utc)
    article_id = article.get('id')
    return (stamp, article_id if type(article_id) is int else 0)


def build_timeline(articles):
    """One merged conversation timeline for a ticket.

    Native articles from every channel, in time order (ties by article
    id), each shown once: articles sharing an id are de-duplicated, and
    the first (earliest) copy wins. Every entry carries its channel and
    its public/private visibility; delivery comes from provider evidence
    only (see delivery.channel_delivery) and is None for private notes
    and inbound articles.
    """
    seen = set()
    unique = []
    for article in sorted(articles, key=article_sort_key):
        article_id = article.get('id')
        if type(article_id) is not int or article_id in seen:
            continue
        seen.add(article_id)
        unique.append(article)
    messages = []
    for article in unique:
        visibility = article_visibility(article)
        messages.append({key: article.get(key) for key in ('id', 'created_at', 'created_by_id', 'from', 'to', 'cc', 'subject', 'type', 'sender', 'internal')} | {'body': body_text(article), 'channel': article_channel(article), 'visibility': visibility, 'delivery': channel_delivery(article) if visibility == 'public' else None, 'merged_from': article.get('merged_from'), 'attachments': [{'id': a['id'], 'filename': a.get('filename', 'Attachment'), 'size': a.get('size')} for a in article_attachments(article) if 'id' in a]})
    return messages


def article_attachments(article):
    files = []
    for key in ('attachments', 'inline_attachments'):
        rows = article.get(key)
        if rows is None:
            continue
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise HTTPException(503, 'Could not verify attachment metadata.')
        files.extend(rows)
    return files


def messenger_reply(request,ticket_id,channel,can_write):
    """Local core only: can the agent reply on this ticket's messenger now, and if not, why."""
    if request.app.state.config.core_backend!='local':return None
    from .core import channels as messengers
    kind=messengers.TYPE_TO_KIND.get(channel or '')
    if kind is None:return None
    from .core.models import CoreTicket
    with request.app.state.sessions() as db:
        ticket=db.get(CoreTicket,ticket_id)
        problem=messengers.reply_check(db,ticket) if ticket is not None else 'Not found.'
        account,contact=messengers.conversation_of(db,ticket) if ticket is not None else (None,None)
        ok,hours=messengers.reply_window(db,account,contact) if account is not None else (False,None)
        window_ends=None
        if account is not None and contact is not None and contact.last_inbound_at is not None and hours:
            from datetime import timedelta,timezone
            last=contact.last_inbound_at if contact.last_inbound_at.tzinfo else contact.last_inbound_at.replace(tzinfo=timezone.utc)
            window_ends=(last+timedelta(hours=hours)).isoformat().replace('+00:00','Z')
    if not can_write and problem is None:problem='You can read this conversation but not reply in this department.'
    spec=messengers.KINDS[kind]
    return {'kind':kind,'type':spec['type'],'label':spec['label'],'max_text':spec['max_text'],'ready':problem is None,'problem':problem,
            'connection':account.name if account is not None else None,'window_ends':window_ends}


@router.get('/tickets/{id}')
def detail(id:int,request:Request,user=Depends(identity)):
    from .ticket_actions import is_spam, read_markers
    from .ticket_fields import get_ticket_fields
    if request.app.state.config.core_backend=='local':
        from .core.models import CoreTicket
        with request.app.state.sessions() as db:
            row=db.get(CoreTicket,id)
            if row is not None and row.deleted_at is not None:
                raise HTTPException(404,'This ticket is in the recycle bin.')
    ticket=checked(user,id)
    articles=ticket_articles(user,id)
    customer=result(user.client.get('/api/v1/users/'+str(ticket['customer_id'])))
    email_from=group_email(user,ticket['group_id']) or connection_email_from(request,ticket['group_id'])
    channel=next((a.get('type') for a in reversed(articles) if a.get('sender')=='Customer' and a.get('internal') is False),None)
    # Agent-initiated email has no inbound customer article yet. Do not
    # override an actual inbound channel when selecting its composer.
    if channel is None:
        channel=next((a.get('type') for a in reversed(articles) if a.get('sender')=='Agent' and a.get('internal') is False and a.get('type')=='email'),None)
    if channel is None:
        # A website chat filed or turned into a ticket continues by email (round 2.5).
        from .db import WorkspaceRecord as _Record
        with request.app.state.sessions() as db:
            from sqlalchemy import select as _select
            if db.scalars(_select(_Record.id).where(_Record.kind=='chat_conversions',_Record.ticket_id==id).limit(1)).first():
                channel='email'
    messages=build_timeline(articles)
    channels=sorted({m['channel'] for m in messages})
    can_write=bool(set(user.groups.get(ticket['group_id'],[])).intersection({'change','full'}))
    with request.app.state.sessions() as db:
        fields=get_ticket_fields(db,id)
        spam=is_spam(db,id)
        markers=read_markers(db,[id],user.id)
    seen=markers.get(id)
    read=seen is not None and same_instant(seen,ticket.get('updated_at'))
    messenger=messenger_reply(request,id,channel,can_write)
    # No customer message yet (a ticket an agent opened with a private note): show the channel the agent chose when
    # creating it, and let an "Email" ticket be answered by email. Messenger replies still need the customer's own message.
    if channel is None and (fields or {}).get('channel'):
        channel=str(fields['channel'])
    merged_into=None
    if ticket.get('state')=='merged':
        can_write=False
        survivor_id=ticket.get('merged_into_id')
        if survivor_id:
            try:
                survivor=user.ticket(survivor_id)
                merged_into={'id':survivor_id,'number':survivor.get('number'),'title':survivor.get('title')}
            except Exception:
                merged_into={'id':survivor_id,'number':None,'title':None}
    return {'merged_into':merged_into,'ticket':ticket_summary(ticket),'fields':fields,'spam':spam,'read':read,'customer':{'id':customer['id'],'name':person_name(customer),'email':customer.get('email'),'phone':customer.get('phone'),'organization_id':customer.get('organization_id'),'created_at':customer.get('created_at')},'messages':messages,'channel':channel or 'note','channels':channels,'can_write':can_write,'can_reply_web':bool(can_write and channel=='web'),'can_reply_email':bool(can_write and channel in ('email','note','phone',None) and email_from and customer.get('email')),'can_reply_whatsapp':bool(messenger and messenger['kind']=='whatsapp' and messenger['ready']),'can_reply_channel':bool(messenger and messenger['ready']),'channel_reply':messenger,'email_from':email_from,'attachment_uploads':scanner_configured(request),'attachment_scanner':scanner_status(request)}


HISTORY_FIELDS={'state':'Status','owner':'Owner','priority':'Priority','group':'Department','customer':'Customer','title':'Subject'}
MESSAGE_KINDS={'customer':'Customer message added','reply':'Reply added','note':'Private note added','system':'System message added'}
DELIVERY_WORDS={'sent':'sent','delivered':'delivered','failed':'failed','bounced':'bounced','uncertain':'not confirmed'}


def history_value(attribute,value):
    if value in (None,''):return 'nothing'
    text=str(value)
    if attribute=='owner' and text=='-':return 'Unassigned'
    if attribute=='priority':text=re.sub(r'^\d+\s+','',text)
    if attribute in ('state','priority'):text=text[:1].upper()+text[1:]
    return text


def history_entry(row,users):
    """One ticket-history row as a sentence an agent can read; None for rows that say nothing useful."""
    kind,attribute=row.get('type'),row.get('attribute')
    if row.get('object') not in ('Ticket','Ticket::Article'):return None
    if row.get('object')=='Ticket::Article':
        if kind=='created':text,category=MESSAGE_KINDS.get(str(row.get('value_to')),'Message added'),'message'
        elif kind=='delivery':text,category='Delivery '+DELIVERY_WORDS.get(str(row.get('value_to')),'updated: '+str(row.get('value_to'))),'delivery'
        else:return None
    elif kind=='created':text,category='Ticket created'+(f" ({channel_name_for_history(row.get('value_to'))})" if row.get('value_to') else ''),'created'
    elif kind=='updated' and attribute:
        label=HISTORY_FIELDS.get(attribute,attribute.replace('_',' ').capitalize())
        text=f"{label} changed from {history_value(attribute,row.get('value_from'))} to {history_value(attribute,row.get('value_to'))}"
        category='status' if attribute=='state' else attribute
    elif kind=='merged_into':text,category=f"Merged into ticket #{row.get('value_to')}",'merged'
    elif kind=='imported':text,category=f"Imported from {row.get('value_to')}",'imported'
    else:return None
    actor_id=row.get('created_by_id')
    person=users.get(str(actor_id)) or users.get(actor_id) or {}
    actor=person.get('name') or ' '.join(filter(None,[person.get('firstname'),person.get('lastname')])) or None
    if actor_id in (None,1):actor=None
    return {'id':row.get('id'),'at':row.get('created_at'),'actor':actor or 'System','category':category,'text':text}


def channel_name_for_history(value):
    return {'email':'email','web':'web form','phone':'phone','chat':'live chat','note':'by an agent','whatsapp':'WhatsApp',
            'telegram':'Telegram','facebook':'Facebook Messenger','api':'API'}.get(str(value),str(value))


@router.get('/tickets/{id}/history')
def ticket_history(id:int,user=Depends(identity)):
    """Who changed what on the ticket, newest first. Read access to the ticket's department is enough."""
    checked(user,id)
    data=result(user.client.get('/api/v1/ticket_history/'+str(id)))
    rows=data.get('history',[]) if isinstance(data,dict) else []
    users=((data.get('assets') or {}).get('User') or {}) if isinstance(data,dict) else {}
    entries=[e for e in (history_entry(r,users) for r in rows if isinstance(r,dict)) if e]
    return {'entries':entries[::-1]}


@router.get('/tickets/{id}/attachments')
def list_ticket_attachments(id:int,request:Request,user=Depends(identity)):
    """Every file on the ticket, across all conversation entries, with
    the article each file belongs to. Download still goes through the
    scan-gated attachment endpoint; this list never returns bytes."""
    checked(user,id)
    articles=ticket_articles(user,id)
    items=[]
    for article in articles:
        for attachment in article_attachments(article):
            if 'id' not in attachment:continue
            items.append({'id':attachment['id'],'article_id':article.get('id'),
                          'filename':attachment.get('filename','Attachment'),
                          'size':attachment.get('size'),
                          'visibility':'private' if article.get('internal') else 'public',
                          'created_at':article.get('created_at'),
                          'download_url':'/priyo/cx/desk/tickets/%d/articles/%d/attachments/%d'%(id,article.get('id'),attachment['id'])})
    return {'items':items,'count':len(items),
            'attachment_uploads':scanner_configured(request),
            'attachment_scanner':scanner_status(request),
            'cloud_attach':'unavailable',
            'cloud_note':'No cloud storage is connected yet. Attach files from your computer instead.'}


@router.get('/tickets/{id}/articles/{article_id}/attachments/{attachment_id}')
def download_attachment(id: int, article_id: int, attachment_id: int, request: Request, user=Depends(identity)):
    checked(user, id)
    articles = ticket_articles(user, id)
    article = next((row for row in articles if row.get('id') == article_id and row.get('ticket_id') == id), None)
    attachment = next((item for item in article_attachments(article) if item.get('id') == attachment_id), None) if article else None
    if attachment is None:
        raise HTTPException(404, 'The attachment is unavailable.')
    return native_attachment_download(user,id,article_id,attachment_id,attachment,request)


@router.post('/tickets/{id}/articles/{article_id}/attachments/{attachment_id}/delete',dependencies=[Depends(mutation)])
def remove_attachment(id:int,article_id:int,attachment_id:int,request:Request,user=Depends(identity)):
    """Remove an already-sent attachment (agent with change access).

    Local core only. Scan-state safe: removal never releases bytes, so a
    pending/blocked file can be removed exactly like a clean one, and no
    scan is run (or bypassed) to delete. The file content row goes only
    when no other attachment references the same SHA-256. Audited in the
    ticket history and the workspace audit log. Portal customers have no
    such route: they can never remove an agent's (or their own sent)
    attachment through the portal.
    """
    ticket=checked(user,id,write=True)
    if request.app.state.config.core_backend!='local':
        raise HTTPException(409,'Removing a sent attachment needs the Priyo core. The file has not been changed.')
    import secrets as _secrets
    from sqlalchemy import func,select
    from .core.models import CoreAttachment,CoreFile,CoreMessage,CoreTicketEvent
    from .workspace import audit as _audit
    with request.app.state.sessions() as db:
        message=db.get(CoreMessage,article_id)
        attachment=db.get(CoreAttachment,attachment_id)
        if message is None or message.ticket_id!=id or attachment is None or attachment.message_id!=article_id:
            raise HTTPException(404,'The attachment is unavailable.')
        detail={'ticket_id':id,'article_id':article_id,'attachment_id':attachment_id,
                'filename':attachment.filename,'size':attachment.size,
                'scan_state':attachment.scan_state,'removed_by':user.id}
        sha256=attachment.sha256
        db.delete(attachment)
        db.flush()
        others=db.scalar(select(func.count(CoreAttachment.id)).where(CoreAttachment.sha256==sha256)) or 0
        if not others:
            stored=db.get(CoreFile,sha256)
            if stored is not None:
                db.delete(stored)
        db.add(CoreTicketEvent(ticket_id=id,actor_id=user.id,action='attachment_removed',
                               field='attachment',old_value=detail['filename'],
                               new_value=detail['scan_state']))
        row=WorkspaceRecord(id=_secrets.token_hex(16),kind='attachment_removals',
                            group_id=ticket.get('group_id') or 0,ticket_id=id,
                            author_id=user.id,data=detail)
        db.add(row)
        db.flush()
        _audit(db,row,user,'ticket.attachment_removed',detail)
        db.commit()
    return {'removed':True,**detail}


def native_attachment_download(user,id,article_id,attachment_id,attachment,request):
    # Callers must independently authorize the ticket, article and file first.
    with user.client.stream('GET', f'/api/v1/ticket_attachment/{id}/{article_id}/{attachment_id}', headers={'Accept': 'application/octet-stream', 'Accept-Encoding': 'identity'}) as response:
        if response.status_code != 200:
            result(response)
        is_html = response.headers.get('content-type', '').split(';')[0].strip().lower() == 'text/html'
        is_download = response.headers.get('content-disposition', '').lower().startswith('attachment')
        if response.headers.get('content-encoding', 'identity') != 'identity' or (is_html and not is_download):
            raise HTTPException(503, 'The helpdesk did not return a downloadable attachment.')
        content = bytearray()
        for chunk in response.iter_bytes(chunk_size=65536):
            if len(content) + len(chunk) > MAX_DOWNLOAD_BYTES:
                raise HTTPException(413, 'This attachment exceeds the 25 MiB workspace download limit.')
            content.extend(chunk)
    # Scan-before-release for native-held files (Phase 3): a file Zammad
    # already holds is re-scanned here before it reaches an agent or
    # customer, and a block also leaves an operator-retrievable
    # quarantine record. A block/unavailable scanner still raises and
    # no bytes are returned.
    gate_native_delivery(request, bytes(content), filename=attachment.get('filename') or 'attachment', ticket_id=id)
    return Response(bytes(content), media_type='application/octet-stream', headers=download_headers(attachment.get('filename')))


class Message(StrictModel):
    request_id:UUID
    mode:Literal['note','email','web','forward','channel']
    body:str=Field(min_length=1,max_length=40000)
    attachments:list[Upload]=Field(default_factory=list,max_length=MAX_FILES)
    # Cc/Bcc are validated single addresses; they are only sent with
    # email and forward messages. `to` is forward-only: an email reply
    # always goes to the ticket's customer, never to an address typed
    # into a reply. `content_type` 'text/html' is the rich-text
    # composer; the body is allowlist-sanitised server-side.
    cc:list[str]=Field(default_factory=list,max_length=5)
    bcc:list[str]=Field(default_factory=list,max_length=5)
    to:str|None=Field(default=None,max_length=200)
    content_type:Literal['text/plain','text/html']='text/plain'
    reply_all:bool=False
    # Round 2.4 (composer_extras): add the agent's own signature / quote the customer's last message.
    signature:bool=False
    quote:bool=False
    # Outbound safety guard: an explicit agent decision to send a
    # message despite overridable findings (outbound_guard.py). Not part
    # of the request fingerprint, so a confirmed resend reuses the same
    # request id; the check runs before any reservation is made.
    guard_override:bool=False
    # @mentions in a private note: agents told in their notification bell. Ids, not names, so a
    # renamed or same-named colleague is never told by mistake; each must be able to read the ticket.
    mentions:list[int]=Field(default_factory=list,max_length=10)


def notify_mentions(request,user,ticket,article_id,mentions):
    """Tell each mentioned agent who can read this ticket's department; returns who was told."""
    told=[]
    group_id=ticket.get('group_id')
    for agent_id in dict.fromkeys(mentions):
        if type(agent_id) is not int or agent_id<=1 or agent_id==user.id:continue
        response=user.client.get(f'/api/v1/users/{agent_id}')
        if response.status_code!=200:continue
        row=response.json()
        rights=(row.get('group_ids') or {}).get(str(group_id)) if isinstance(row,dict) else None
        if not row.get('active') or not isinstance(rights,list) or not {'full','change','read'}.intersection(rights):continue
        told.append(agent_id)
    if told:
        from .core_events import notify
        with request.app.state.sessions() as db:
            for agent_id in told:
                notify(db,recipient_id=agent_id,ticket_id=ticket['id'],group_id=group_id,kind='mention',
                       title=f"{user.name} mentioned you on #{ticket.get('number')} {ticket.get('title','')}",key=article_id)
            db.commit()
    return told


@router.post('/tickets/{id}/messages',dependencies=[Depends(mutation)])
def message(id:int,payload:Message,request:Request,user=Depends(identity)):
    ticket=checked(user,id,True)
    for address in list(payload.cc)+list(payload.bcc):
        if not single_email(address):raise HTTPException(422,'Cc and Bcc must each be a single valid email address.')
    if payload.to is not None and payload.mode!='forward':
        raise HTTPException(422,'A recipient address can only be set when forwarding.')
    if payload.mentions and payload.mode!='note':
        raise HTTPException(422,'Mention colleagues in a private note, not in a message to the customer.')
    body=payload.body
    content_type=payload.content_type
    if content_type=='text/html':
        if payload.mode=='note':
            body=body_text({'body':body,'content_type':'text/html'})
            content_type='text/plain'
        else:
            body=sanitize_html_body(body)
            if not body:raise HTTPException(422,'The message has no readable text after formatting was removed.')
    if payload.signature or payload.quote:
        from .composer_extras import add_extras
        body=add_extras(request,user,id,mode=payload.mode,body=body,content_type=content_type,signature=payload.signature,quote=payload.quote)
    if payload.mode!='note':
        from .outbound_guard import enforce
        plain=body_text({'body':body,'content_type':'text/html'}) if content_type=='text/html' else body
        with request.app.state.sessions() as db:
            enforce(db,user,plain,payload.guard_override,id,payload.mode)
    data={'ticket_id':id,'body':body,'content_type':content_type,'type':'note','sender':'Agent','internal':True}
    if payload.mode=='email':
        context=detail(id,request,user)
        if not context['can_reply_email']:raise HTTPException(409,'Internal notes only — no sending channel connected. Connect a sending mailbox for this department (Setup › Channels) and make sure the customer has an email address.')
        data.update(type='email',internal=False,to=context['customer']['email'],**{'from':context['email_from']},subject='Re: '+ticket['title'])
        if payload.cc:data['cc']=payload.cc
        if payload.bcc:data['bcc']=payload.bcc
    if payload.mode=='web':
        if not detail(id,request,user)['can_reply_web']:raise HTTPException(409,'Public web replies require a web conversation and current write access.')
        data.update(type='web',internal=False)
    if payload.mode=='channel':
        context=detail(id,request,user)
        if not context['can_reply_channel']:
            reason=(context.get('channel_reply') or {}).get('problem') or 'Messenger replies are not available for this conversation.'
            raise HTTPException(409,reason)
        data.update(type=context['channel_reply']['type'],internal=False)
        if payload.attachments:raise HTTPException(422,'Files cannot be sent on messengers yet. Send the text, or reply by email with the file.')
    if payload.mode=='forward':
        sender=group_email(user,ticket['group_id']) or connection_email_from(request,ticket['group_id'])
        if not sender:raise HTTPException(422,'Forwarding needs an active native email address for this department.')
        if not payload.to or not single_email(payload.to):raise HTTPException(422,'Enter a single valid email address to forward to.')
        data.update(type='email',internal=False,to=payload.to,**{'from':sender},subject='Fwd: '+ticket['title'])
        if payload.cc:data['cc']=payload.cc
        if payload.bcc:data['bcc']=payload.bcc
    files=prepare_uploads(payload.attachments)
    if files:data['attachments']=[file for file, _ in files]
    fingerprint=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest();key=str(payload.request_id)
    with request.app.state.sessions() as db:
        existing=db.get(NativeAction,key)
        if existing is None:
            # A blocked or unavailable scan leaves the request unsent and unreserved.
            for _, content in files:scan(request, content)
            existing=NativeAction(id=key,actor_id=user.id,ticket_id=id,fingerprint=fingerprint,status='pending')
            try:db.add(existing);db.commit()
            except IntegrityError:
                db.rollback();existing=db.get(NativeAction,key)
        if existing.actor_id!=user.id or existing.ticket_id!=id or existing.fingerprint!=fingerprint:
            raise HTTPException(409,'This request identifier was already used for another action.')
        # Only the transaction which created the reservation may dispatch.
        if existing.status=='posted':return {'article_id':existing.article_id,'status':'posted','duplicate':True,'delivery':'queued' if payload.mode in ('email','forward','channel') else 'recorded' if payload.mode=='web' else 'internal'}
        # A pre-existing reservation is handled below through the atomic claim.
        from sqlalchemy import update
        claim=db.execute(update(NativeAction).where(NativeAction.id==key,NativeAction.status=='pending').values(status='sending'))
        db.commit()
        if claim.rowcount!=1:raise HTTPException(409,'This request is already submitted or its result is uncertain. Check the conversation before trying again.')
        try:
            response=user.client.post('/api/v1/ticket_articles',params={'expand':'true'},json=data)
        except httpx.HTTPError:
            existing.status='unknown';db.commit()
            raise HTTPException(409,'The connection ended before the helpdesk confirmed saving the message. Check the conversation; this request will not be resent automatically.') from None
        if response.status_code not in (200,201):
            existing.status='unknown' if response.status_code>=500 else 'rejected';db.commit()
            raise HTTPException(409,'The helpdesk did not confirm the message. Check the conversation before sending again.')
        try:
            native=response.json()
            if not isinstance(native,dict) or type(native.get('id')) is not int or native['id']<=0:raise ValueError('Invalid article response.')
        except (ValueError,TypeError):
            existing.status='unknown';db.commit()
            raise HTTPException(409,'The service returned an unconfirmed message result. Check the conversation before sending again.') from None
        existing.status='posted';existing.article_id=native['id'];db.commit()
        told=notify_mentions(request,user,ticket,native['id'],payload.mentions) if payload.mentions else []
        return {'article_id':native['id'],'status':'posted','duplicate':False,'mentioned':told,'delivery':'queued' if payload.mode in ('email','forward','channel') else 'recorded' if payload.mode=='web' else 'internal'}


@router.get('/tickets/{id}/messages/{request_id}')
def message_receipt(id:int,request_id:UUID,request:Request,user=Depends(identity)):
    checked(user,id)
    with request.app.state.sessions() as db:
        action=db.get(NativeAction,str(request_id))
        if action is None or action.actor_id!=user.id or action.ticket_id!=id:
            raise HTTPException(404,'No send receipt is available for this request.')
        return {'status':action.status,'article_id':action.article_id,'delivery':'not_confirmed'}


# Fields the native PUT accepts. Everything else in Change is a bridge
# overlay field and is stored beside the ticket, never sent to Zammad.
NATIVE_CHANGE_FIELDS={'owner_id','group_id','state_id','priority_id','title','pending_time'}
OVERLAY_CHANGE_FIELDS={'due_date','classification','product','language','tags','channel'}

class Change(StrictModel):
    updated_at:str=Field(min_length=1,max_length=60)
    owner_id:int|None=Field(default=None,gt=0,strict=True)
    group_id:int|None=Field(default=None,gt=0,strict=True)
    state_id:int|None=Field(default=None,gt=0,strict=True)
    priority_id:int|None=Field(default=None,gt=0,strict=True)
    title:str|None=Field(default=None,min_length=1,max_length=200)
    due_date:str|None=Field(default=None,max_length=60)
    classification:str|None=Field(default=None,max_length=40)
    product:str|None=Field(default=None,max_length=120)
    language:str|None=Field(default=None,max_length=10)
    tags:list[str]|None=Field(default=None,max_length=20)
    channel:str|None=Field(default=None,max_length=40)
    # Snooze: with a pending state (3 "pending reminder" wakes up open, 7 "pending close" closes), the
    # moment it happens, as an ISO 8601 time with a time zone. The background work does the waking.
    pending_time:str|None=Field(default=None,max_length=40)



def _stale_change_info(request, ticket_id, expected_updated_at, actor_id, attempted_fields):
    """(exempt, info) for a stale snapshot on the local core (D36).

    Reads the ticket events recorded after the caller's snapshot. On a
    non-local backend there is no event log to consult, so nothing is
    exempt there beyond the idempotent-desired-state check.
    """
    if request.app.state.config.core_backend != 'local':
        return False, {}
    try:
        since = datetime.fromisoformat(str(expected_updated_at).replace('Z', '+00:00'))
    except ValueError:
        return False, {}
    if since.tzinfo is None:
        since = since.replace(tzinfo=timezone.utc)
    from sqlalchemy import select as _select
    from .core.models import CoreTicketEvent, CoreUser
    from .core.service_account import SERVICE_EMAIL
    with request.app.state.sessions() as db:
        events = [{'actor_id': e.actor_id, 'field': e.field,
                   'created_at': e.created_at.isoformat() if e.created_at else None}
                  for e in db.scalars(_select(CoreTicketEvent)
                                      .where(CoreTicketEvent.ticket_id == ticket_id)
                                      .order_by(CoreTicketEvent.id))
                  if e.created_at and (e.created_at if e.created_at.tzinfo
                                       else e.created_at.replace(tzinfo=timezone.utc)) > since]
        service_ids = [row.id for row in db.scalars(
            _select(CoreUser).where(CoreUser.email == SERVICE_EMAIL))]
        exempt, info = assess_stale_change(events, actor_id=actor_id,
                                           attempted_fields=attempted_fields,
                                           system_actor_ids=service_ids)
        if info.get('changed_by_id'):
            person = db.get(CoreUser, info['changed_by_id'])
            if person is not None:
                info['changed_by'] = (' '.join(part for part in
                                               (person.firstname, person.lastname) if part)
                                      or person.email or f"Agent #{person.id}")
    return exempt, info


@router.put('/tickets/{id}',dependencies=[Depends(mutation)])
def change(id:int,payload:Change,request:Request,user=Depends(identity)):
    # Increment 1: Zammad 7.3.0 has no observed compare-and-swap on the
    # ticket update, so this is detection + serialisation, not
    # atomicity. ``updated_at`` is a precheck value only; it is never
    # forwarded to Zammad as a CAS token. No automatic retry: a caller
    # that receives 409 must refresh and decide explicitly.
    from .ticket_fields import get_ticket_fields, upsert_ticket_fields, validate_overlay_fields
    ticket=checked(user,id,True)
    # A2-F-2: unknown status/priority ids are a client error with a
    # field error, not a 503 from the native write.
    if payload.state_id is not None and payload.state_id not in (1,2,3,4,7,8):
        _create_field_error('state_id','Choose a status: New, Open, Pending, Pending reminder, Pending close or Closed.')
    if payload.priority_id is not None and payload.priority_id not in (1,2,3,4):
        _create_field_error('priority_id','Choose a priority: Low, Normal, High or Urgent.')
    raw=payload.model_dump(exclude_none=True);raw.pop('updated_at')
    if not raw:raise HTTPException(422,'Choose a field to update.')
    native_data={k:v for k,v in raw.items() if k in NATIVE_CHANGE_FIELDS}
    overlay_raw={k:v for k,v in raw.items() if k in OVERLAY_CHANGE_FIELDS}
    overlay=validate_overlay_fields(overlay_raw)
    if not native_data and not overlay:raise HTTPException(422,'Choose a field to update.')
    if payload.pending_time is not None:
        if payload.state_id not in (3,7):raise HTTPException(422,'A snooze time goes with a pending state.')
        try:
            when=datetime.fromisoformat(payload.pending_time.replace('Z','+00:00'))
        except ValueError:
            raise HTTPException(422,'Give the snooze time as a date and time.') from None
        if when.tzinfo is None or when<=datetime.now(timezone.utc):raise HTTPException(422,'Choose a snooze time in the future.')
        native_data['pending_time']=when.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00','Z')  # whole seconds survive every round trip
    elif payload.state_id in (3,7) and not ticket.get('pending_time'):
        raise HTTPException(422,'Choose when the snoozed ticket should come back.')
    if not same_instant(payload.updated_at,ticket.get('updated_at')):
        # D36: a change that already landed, or a stale snapshot caused
        # only by the caller's own/system writes or unrelated fields, is
        # not a conflict. Only another person's overlapping edit is.
        with request.app.state.sessions() as _db:
            _overlay_now=get_ticket_fields(_db,id)
        if already_in_desired_state(native_data,ticket,overlay,_overlay_now):
            return {**ticket_summary(ticket),'fields':_overlay_now}
        _exempt,_info=_stale_change_info(request,id,payload.updated_at,user.id,set(native_data)|set(overlay))
        if not _exempt:
            raise_conflict(request.app.state.sessions,ticket_id=id,actor_id=user.id,expected_updated_at=payload.updated_at,current=ticket,attempted=raw,outcome='precheck_conflict',info=_info)
    if payload.group_id:user.group(payload.group_id,True)
    with ticket_write_lock(id):
        with request.app.state.sessions() as db:
            try:
                acquire_bridge_lock(db,id)
                # Fresh re-read after the eligibility window: a change
                # that landed while the agent was editing must be
                # caught here, not after the PUT has overwritten it.
                fresh=user.fresh_ticket(id)
                user.group(fresh['group_id'],True)
                if not same_instant(payload.updated_at,fresh.get('updated_at')):
                    _exempt,_info=_stale_change_info(request,id,payload.updated_at,user.id,set(native_data)|set(overlay))
                    if not _exempt and not already_in_desired_state(native_data,fresh,overlay,get_ticket_fields(db,id)):
                        raise_conflict(request.app.state.sessions,ticket_id=id,actor_id=user.id,expected_updated_at=payload.updated_at,current=fresh,attempted=raw,outcome='precheck_conflict',info=_info)
                # Phase 5: approval-gated transitions are enforced here,
                # server-side, before the native PUT — never only in the UI.
                # Returns the approved approval to consume after a
                # verified write, or None when no gate applies; raises
                # 409 approval_required (and records the refusal) when
                # the transition is unapproved.
                approved_gate=None
                if payload.state_id is not None:
                    from .approval_gates import enforce_transition
                    approved_gate=enforce_transition(
                        db, ticket_id=id,
                        state_id=payload.state_id, actor_id=user.id)
                if payload.owner_id and payload.owner_id!=1:
                    from .workspace import person
                    person(user,payload.owner_id)
                    # Native check_owner_active silently replaces an ineligible owner with
                    # Unassigned. Use native direct/role group resolution before the write.
                    meta=result(user.client.get('/api/v1/ticket_overview'))
                    try:
                        eligible=meta['form_meta']['dependencies']['group_id'][str(payload.group_id or fresh['group_id'])]['owner_id']
                        if not isinstance(eligible,list) or any(type(value) is not int or value<=0 for value in eligible):
                            raise ValueError('Invalid native owner metadata')
                    except (KeyError,TypeError,ValueError):
                        raise HTTPException(503,'Could not verify department assignees. Refresh before assigning.') from None
                    if payload.owner_id not in eligible:
                        raise HTTPException(422,'Choose an active agent with full access to the selected department.')
                written=None
                if native_data:
                    response=user.client.put(f'/api/v1/tickets/{id}',params={'expand':'true'},json=native_data)
                    written=ticket_summary(result(response))
                    # Post-write verification: if the re-read disagrees
                    # with what was requested, report a conflict instead
                    # of a silent success. Do not revert automatically.
                    after=user.fresh_ticket(id)
                    mismatched=post_write_mismatches(native_data,after)
                    if mismatched:
                        raise_conflict(request.app.state.sessions,ticket_id=id,actor_id=user.id,expected_updated_at=payload.updated_at,current=after,attempted=raw,outcome='post_write_mismatch')
                if overlay:
                    upsert_ticket_fields(db,ticket_id=id,group_id=fresh.get('group_id') or 1,author_id=user.id,fields=overlay)
                if approved_gate is not None:
                    # One approval authorises exactly one transition.
                    gate_row=db.get(WorkspaceRecord,approved_gate.id)
                    if gate_row is not None:
                        from .approval_gates import consume_approval
                        consume_approval(db,gate_row,user)
                db.commit()
                if written is None:
                    written=ticket_summary(user.fresh_ticket(id))
                with request.app.state.sessions() as odb:
                    fields=get_ticket_fields(odb,id)
                written={**written,'fields':fields}

            except HTTPException:
                db.rollback()
                raise
    # Increment 28: automatic routing on ticket update — only when the
    # update was not itself an assignment decision (the payload did not
    # set owner_id) and only for tickets still unassigned; see
    # auto_routing.maybe_auto_route. Runs outside the per-ticket write
    # lock above, because the router takes that lock itself. The
    # returned summary is the pre-routing state; the routing outcome
    # is in the allocation history (GET /tickets/{id}/routing).
    if payload.owner_id is None:
        from .auto_routing import maybe_auto_route
        maybe_auto_route(request.app.state.sessions, user, id, trigger='updated')
    return written


@router.get('/customers')
def customers(q:str=Query(min_length=2,max_length=100),page:int=Query(default=1,ge=1,le=10000),user=Depends(identity)):
    rows=result(user.client.get('/api/v1/users/search',params={'query':q,'permissions[]':'ticket.customer','page':page,'per_page':30,'expand':'true'}))
    return {'items':[{'id':r['id'],'name':person_name(r),'email':r.get('email'),'phone':r.get('phone'),'organization_id':r.get('organization_id')} for r in rows if r.get('active',True)],'next_page':page+1 if len(rows)==30 else None}


@router.get('/reports')
def reports(user=Depends(identity)):
    assets=ticket_filter_assets(user)
    counts={}
    for name in ('open','unassigned','high_priority','closed'):
        params=queue_parameters(user,view=name,assets=assets)
        if params is None:
            counts[name]=0
            continue
        params['only_total_count']='true'
        data=result(user.client.get('/api/v1/tickets/search',params=params))
        if not isinstance(data,dict) or type(data.get('total_count')) is not int or data['total_count']<0:raise HTTPException(503,'Native ticket counts are unavailable.')
        counts[name]=data['total_count']
    from .db import utcnow
    return {'counts':counts,'scope':'Tickets visible to your account','as_of':utcnow()}


# One channel-workload definition for HQ and Reports (A2-B-1): every
# ticket that is not closed/merged, counted once by its effective
# creation channel — the channel an agent chose on the new-ticket form
# (overlay fields.channel) wins, then the widget source, then the first
# article type; agent/note-created tickets land in "team" instead of
# vanishing. Rows therefore always sum to the header total.
CHANNEL_WORKLOAD_KEYS=('email','whatsapp','facebook','messenger','instagram',
                       'telegram','sms','phone','web','widget','x','chat','api','team','other')
_ARTICLE_TYPE_CHANNEL={name:key for key,names in TICKET_SOURCES.items() for name in names}
_WORKLOAD_STATES=('new','open','pending','pending reminder','pending close')


def channel_workload(request,user,owner_id=None):
    channels={key:0 for key in CHANNEL_WORKLOAD_KEYS}
    readable={gid for gid,rights in user.groups.items()
              if {'full','change','read'}.intersection(rights)}
    if request is not None and request.app.state.config.core_backend=='local':
        from sqlalchemy import select
        from .core.models import CoreTicket
        with request.app.state.sessions() as db:
            query=select(CoreTicket.id,CoreTicket.channel,CoreTicket.fields).where(
                CoreTicket.state.in_(_WORKLOAD_STATES),
                CoreTicket.deleted_at.is_(None),
                CoreTicket.group_id.in_(readable or {0}))
            if owner_id is not None:
                query=query.where(CoreTicket.owner_id==owner_id)
            rows=db.execute(query).all()
            chosen={}
            if rows:
                for ticket_id,data in db.execute(select(
                        WorkspaceRecord.ticket_id,WorkspaceRecord.data).where(
                        WorkspaceRecord.kind=='ticket_fields',
                        WorkspaceRecord.ticket_id.in_([r[0] for r in rows]))):
                    channel=(data or {}).get('channel')
                    if channel in channels:
                        chosen[ticket_id]=channel
        for ticket_id,article_type,fields in rows:
            key=chosen.get(ticket_id)
            if key is None and isinstance(fields,dict) and fields.get('source')=='widget':
                key='widget'
            if key is None:
                key=_ARTICLE_TYPE_CHANNEL.get(article_type,'other')
            channels[key]+=1
        return channels
    # Native (Zammad) fallback: article-type counts over the same states.
    # The chosen-channel overlay and widget source cannot be expressed in
    # native search, so those tickets count under their article type.
    assets=ticket_filter_assets(user)
    for source_key in CHANNEL_WORKLOAD_KEYS:
        if source_key in ('widget','other'):
            continue
        total=0
        for view in ('open','pending'):
            params=queue_parameters(user,view=view,source=source_key,assets=assets)
            if params is None:
                continue
            if owner_id is not None:
                params['condition[ticket.owner_id][operator]']='is'
                params['condition[ticket.owner_id][value][]']=[str(owner_id)]
            params['only_total_count']='true'
            data=result(user.client.get('/api/v1/tickets/search',params=params))
            if not isinstance(data,dict) or type(data.get('total_count')) is not int or data['total_count']<0:raise HTTPException(503,'Native ticket counts are unavailable.')
            total+=data['total_count']
        channels[source_key]=total
    return channels


@router.get('/reports/channels')
def channel_reports(request:Request,user=Depends(identity)):
    from .db import utcnow
    return {'channels':channel_workload(request,user),'as_of':utcnow(),
            'scope':'Tickets not closed or merged (new, open and pending), by creation channel'}


def asset_rows(assets,name):
    native_names={'KnowledgeBaseAnswer':'KnowledgeBase::Answer','KnowledgeBaseCategory':'KnowledgeBase::Category','KnowledgeBaseAnswerTranslation':'KnowledgeBase::Answer::Translation','KnowledgeBaseCategoryTranslation':'KnowledgeBase::Category::Translation','KnowledgeBaseAnswerTranslationContent':'KnowledgeBase::Answer::Translation::Content'}
    data=assets.get(name,assets.get(native_names.get(name,name),assets.get(name.replace('KnowledgeBase','KnowledgeBase::',1),{})))
    return list(data.values()) if isinstance(data,dict) else data if isinstance(data,list) else []


def knowledge_assets(user,content_ids=None):
    data=result(user.client.post('/api/v1/knowledge_bases/init',json={'answer_translation_content_ids':content_ids or []}))
    if not isinstance(data,dict):raise HTTPException(503,'The knowledge service returned an invalid response.')
    return data


def knowledge_rows(assets):
    answers={r['id']:r for r in asset_rows(assets,'KnowledgeBaseAnswer')}
    categories={r['id']:r for r in asset_rows(assets,'KnowledgeBaseCategory')}
    translations=asset_rows(assets,'KnowledgeBaseAnswerTranslation')
    category_names={(r['category_id'],r.get('kb_locale_id')):r.get('title','Knowledge') for r in asset_rows(assets,'KnowledgeBaseCategoryTranslation')}
    items=[]
    for row in translations:
        answer=answers.get(row.get('answer_id'))
        if not answer:continue
        category=categories.get(answer.get('category_id'),{})
        items.append({'id':row['id'],'answer_id':answer['id'],'title':row.get('title','Untitled article'),'content_id':row.get('content_id'),'locale_id':row.get('kb_locale_id'),'category':category_names.get((category.get('id'),row.get('kb_locale_id')),'Knowledge base'),'updated_at':row.get('updated_at'),'visibility':effective_visibility(answer)})
    return items


@router.get('/knowledge')
def knowledge(q:str=Query(default='',max_length=200),offset:int=Query(default=0,ge=0),user=Depends(identity)):
    items=knowledge_rows(knowledge_assets(user));items=[r for r in items if r['visibility']!='archived' and q.casefold() in (r['title']+' '+r['category']).casefold()]
    return {'items':[{k:v for k,v in row.items() if k!='content_id'} for row in items[offset:offset+50]],'next_offset':offset+50 if len(items)>offset+50 else None}


@router.get('/knowledge/{id:int}')
def knowledge_article(id:int,user=Depends(identity)):
    item=next((r for r in knowledge_rows(knowledge_assets(user)) if r['id']==id),None)
    if item is None or item['visibility']=='archived':raise HTTPException(404,'Knowledge article not found or not accessible.')
    assets=knowledge_assets(user,[item['content_id']]);contents=asset_rows(assets,'KnowledgeBaseAnswerTranslationContent')
    content=next((r for r in contents if r['id']==item['content_id']),None)
    if content is None:raise HTTPException(403,'You do not have permission to read this article.')
    return {k:v for k,v in item.items() if k!='content_id'}|{'body':body_text({'body':content.get('body',''),'content_type':'text/html'})}
