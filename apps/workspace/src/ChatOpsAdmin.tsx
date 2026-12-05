import {useEffect,useState} from 'react'
import {api} from './types'
import './zoho-inc29.css'

// Chat operations admin (increment 29): departments, canned replies,
// chat + visitor routing rules, proactive triggers, visitors / leads /
// users, Answer Hub (FAQs + live KB articles) and the Zobot-equivalent
// bot builder. Manager-only surfaces; the endpoints enforce that.
type Department={id:string;name:string;public:boolean;operator_ids:number[];notify_transcript:boolean;notify_feedback:boolean;notify_missed:boolean;enabled:boolean}
type Canned={id:string;title:string;body:string;visibility:string;tags:string[];enabled:boolean;seeded:boolean}
type Rule={id:string;name:string;kind:string;audience:{field:string;operator:string;value:string}|null;target:string;department_id:string|null;routing_type:string;enabled:boolean}
type Trigger={id:string;name:string;audience:{field:string;operator:string;value:string}|null;action:string;delay_seconds:number;greeting:string;operator_id:number|null;enabled:boolean}
type Visitor={id:string;name:string;email:string;phone:string;kind:string;verified:boolean}
type Faq={id:string;question:string;answer:string;category:string;published:boolean}
type Bot={id:string;name:string;steps:{id:string;kind:string;text?:string;next?:string|null}[];published:boolean}
type HubArticle={id:number;title:string;category:string;visibility:string}

const ROUTING_TYPES=['first_available','least_loaded','one_by_one','simultaneous']
const AUDIENCE_FIELDS=['page_title','referrer','page_url','country']
const AUDIENCE_OPERATORS=['is','is_not','contains','starts_with']

export default function ChatOpsAdmin({groupId}:{groupId:number}){
 const [tab,setTab]=useState<'departments'|'canned'|'routing'|'triggers'|'visitors'|'answer'|'bots'>('departments')
 const [error,setError]=useState('');const [notice,setNotice]=useState('')
 const [departments,setDepartments]=useState<Department[]>([])
 const [canned,setCanned]=useState<Canned[]>([])
 const [rules,setRules]=useState<Rule[]>([])
 const [triggers,setTriggers]=useState<Trigger[]>([])
 const [visitors,setVisitors]=useState<Visitor[]>([])
 const [faqs,setFaqs]=useState<Faq[]>([])
 const [hub,setHub]=useState<HubArticle[]>([])
 const [bots,setBots]=useState<Bot[]>([])
 const [deptName,setDeptName]=useState('');const [deptOperators,setDeptOperators]=useState('')
 const [ruleName,setRuleName]=useState('');const [ruleKind,setRuleKind]=useState('chat');const [ruleType,setRuleType]=useState('first_available')
 const [ruleField,setRuleField]=useState('page_title');const [ruleOp,setRuleOp]=useState('is');const [ruleValue,setRuleValue]=useState('')
 const [triggerName,setTriggerName]=useState('');const [triggerDelay,setTriggerDelay]=useState(10);const [triggerGreeting,setTriggerGreeting]=useState('')
 const [triggerField,setTriggerField]=useState('page_title');const [triggerOp,setTriggerOp]=useState('is');const [triggerValue,setTriggerValue]=useState('')
 const [faqQ,setFaqQ]=useState('');const [faqA,setFaqA]=useState('');const [faqCategory,setFaqCategory]=useState('General')
 const [botName,setBotName]=useState('')
 async function load(){
  setError('')
  try{
   const [d,c,r,t,v,f,h,b]=await Promise.all([
    api<{items:Department[]}>('/cx/chat/departments'),
    api<{items:Canned[]}>('/cx/chat/canned-replies'),
    api<{items:Rule[]}>('/cx/chat/routing-rules'),
    api<{items:Trigger[]}>('/cx/chat/triggers'),
    api<{items:Visitor[]}>('/cx/chat/visitors'),
    api<{items:Faq[]}>('/cx/chat/answer-hub/faqs'),
    api<{items:HubArticle[];synced_from:string}>('/cx/chat/answer-hub/articles'),
    api<{items:Bot[]}>('/cx/chat/bots')])
   setDepartments(d.items);setCanned(c.items);setRules(r.items);setTriggers(t.items);setVisitors(v.items);setFaqs(f.items);setHub(h.items);setBots(b.items)
  }catch(e){setError((e as Error).message)}
 }
 useEffect(()=>{void load()},[]) // eslint-disable-line react-hooks/exhaustive-deps
 async function post(path:string, body:unknown){
  setError('');setNotice('')
  try{await api(path,'POST',body);setNotice('Saved.');void load()}catch(e){setError((e as Error).message)}
 }
 return <div className="kb29-section">
  <div className="kb29-section-head"><div><h2>Chat settings</h2><p>Departments, replies, routing, triggers, visitors, Answer Hub and bots — the operator-side setup for live chat.</p></div></div>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {notice&&<p className="kb29-notice" role="status">{notice}</p>}
  <div className="kb29-tabs" role="tablist" aria-label="Chat settings">
   {([['departments','Departments'],['canned','Canned replies'],['routing','Routing'],['triggers','Triggers'],['visitors','Visitors'],['answer','Answer Hub'],['bots','Bots']] as const).map(([id,label])=><button key={id} role="tab" aria-selected={tab===id} className={tab===id?'selected':''} onClick={()=>setTab(id)}>{label}</button>)}
  </div>
  {tab==='departments'&&<>
   <ul className="kb29-list">{departments.map(d=><li key={d.id}><strong>{d.name}</strong> — {d.public?'public':'private'} · operators: {d.operator_ids.join(', ')||'none'} · transcript {d.notify_transcript?'on':'off'} · feedback {d.notify_feedback?'on':'off'} · missed {d.notify_missed?'on':'off'}</li>)}</ul>
   {!departments.length&&<p className="kb29-hint">No chat departments yet.</p>}
   <div className="kb29-form"><h3>New department</h3>
    <label>Name<input value={deptName} onChange={e=>setDeptName(e.target.value)} placeholder="Support"/></label>
    <label>Operator ids (comma separated)<input value={deptOperators} onChange={e=>setDeptOperators(e.target.value)} placeholder="3, 7"/></label>
    <button className="desk-primary" disabled={!deptName.trim()} onClick={()=>{void post('/cx/chat/departments',{group_id:groupId,name:deptName.trim(),operator_ids:deptOperators.split(',').map(s=>Number(s.trim())).filter(n=>Number.isInteger(n)&&n>0)});setDeptName('');setDeptOperators('')}}>Create department</button>
   </div>
  </>}
  {tab==='canned'&&<>
   <button className="desk-secondary" onClick={()=>void post('/cx/chat/canned-replies/seed-defaults',{})}>Seed the 9 default replies</button>
   <ul className="kb29-list">{canned.map(c=><li key={c.id}><strong>{c.title}</strong> — {c.body}{c.tags.length?` · tags: ${c.tags.join(', ')}`:''}{c.seeded?' · default':''}</li>)}</ul>
   {!canned.length&&<p className="kb29-hint">No canned replies yet. Seed the defaults or add your own — typing “/” in the chat composer opens them.</p>}
  </>}
  {tab==='routing'&&<>
   <ul className="kb29-list">{rules.map(r=><li key={r.id}><strong>{r.name}</strong> — {r.kind} · {r.routing_type} · target {r.target}{r.audience?` · when ${r.audience.field} ${r.audience.operator} “${r.audience.value}”`:''}</li>)}</ul>
   {!rules.length&&<p className="kb29-hint">No routing rules yet. Without a rule, chats go to the first available operator.</p>}
   <div className="kb29-form"><h3>New routing rule</h3>
    <label>Name<input value={ruleName} onChange={e=>setRuleName(e.target.value)} placeholder="Support routing"/></label>
    <label>Kind<select value={ruleKind} onChange={e=>setRuleKind(e.target.value)}><option value="chat">Chat routing</option><option value="visitor">Visitor routing</option></select></label>
    <label>Routing type<select value={ruleType} onChange={e=>setRuleType(e.target.value)}>{ROUTING_TYPES.map(t=><option key={t} value={t}>{t.replaceAll('_',' ')}</option>)}</select></label>
    <label>Audience field<select value={ruleField} onChange={e=>setRuleField(e.target.value)}>{AUDIENCE_FIELDS.map(f=><option key={f} value={f}>{f}</option>)}</select></label>
    <label>Operator<select value={ruleOp} onChange={e=>setRuleOp(e.target.value)}>{AUDIENCE_OPERATORS.map(o=><option key={o} value={o}>{o.replace('_',' ')}</option>)}</select></label>
    <label>Value<input value={ruleValue} onChange={e=>setRuleValue(e.target.value)} placeholder="e.g. Pricing"/></label>
    <button className="desk-primary" disabled={!ruleName.trim()||!ruleValue.trim()} onClick={()=>{void post('/cx/chat/routing-rules',{group_id:groupId,name:ruleName.trim(),kind:ruleKind,routing_type:ruleType,audience:{field:ruleField,operator:ruleOp,value:ruleValue.trim()},target:'all_available'});setRuleName('');setRuleValue('')}}>Create rule</button>
   </div>
  </>}
  {tab==='triggers'&&<>
   <ul className="kb29-list">{triggers.map(t=><li key={t.id}><strong>{t.name}</strong> — {t.action} after {t.delay_seconds}s{t.audience?` · when ${t.audience.field} ${t.audience.operator} “${t.audience.value}”`:''}{t.greeting?` · “${t.greeting}”`:''}</li>)}</ul>
   {!triggers.length&&<p className="kb29-hint">No proactive triggers yet. A trigger invites a visitor to chat after they have been on a page for a while.</p>}
   <div className="kb29-form"><h3>New trigger</h3>
    <label>Name<input value={triggerName} onChange={e=>setTriggerName(e.target.value)} placeholder="Welcome invite"/></label>
    <label>Invite after (seconds)<input type="number" min={0} max={3600} value={triggerDelay} onChange={e=>setTriggerDelay(Number(e.target.value))}/></label>
    <label>Greeting<input value={triggerGreeting} onChange={e=>setTriggerGreeting(e.target.value)} placeholder="Hi there! How can I help?"/></label>
    <label>Audience field<select value={triggerField} onChange={e=>setTriggerField(e.target.value)}>{AUDIENCE_FIELDS.map(f=><option key={f} value={f}>{f}</option>)}</select></label>
    <label>Operator<select value={triggerOp} onChange={e=>setTriggerOp(e.target.value)}>{AUDIENCE_OPERATORS.map(o=><option key={o} value={o}>{o.replace('_',' ')}</option>)}</select></label>
    <label>Value<input value={triggerValue} onChange={e=>setTriggerValue(e.target.value)} placeholder="e.g. Pricing"/></label>
    <button className="desk-primary" disabled={!triggerName.trim()||!triggerValue.trim()} onClick={()=>{void post('/cx/chat/triggers',{group_id:groupId,name:triggerName.trim(),action:'invite',delay_seconds:triggerDelay,greeting:triggerGreeting.trim(),audience:{field:triggerField,operator:triggerOp,value:triggerValue.trim()}});setTriggerName('');setTriggerValue('');setTriggerGreeting('')}}>Create trigger</button>
   </div>
  </>}
  {tab==='visitors'&&<>
   <p>Leads: {visitors.filter(v=>v.kind==='lead').length} · Users: {visitors.filter(v=>v.kind==='user').length} · Total: {visitors.length}</p>
   <ul className="kb29-list">{visitors.map(v=><li key={v.id}><strong>{v.name}</strong> — {v.kind}{v.email?` · ${v.email}`:''}{v.phone?` · ${v.phone}`:''}{v.verified?' · verified':''}</li>)}</ul>
   {!visitors.length&&<p className="kb29-hint">No visitors recorded yet. A visitor appears here when the widget reports them — leads have no email or phone, users do.</p>}
  </>}
  {tab==='answer'&&<>
   <h3>FAQs</h3>
   <ul className="kb29-list">{faqs.map(f=><li key={f.id}><strong>{f.question}</strong> — {f.category}{f.published?' · published':' · draft'}</li>)}</ul>
   {!faqs.length&&<p className="kb29-hint">No FAQs yet.</p>}
   <div className="kb29-form"><h3>New FAQ</h3>
    <label>Question<input value={faqQ} onChange={e=>setFaqQ(e.target.value)} placeholder="How do I start a chat?"/></label>
    <label>Answer<input value={faqA} onChange={e=>setFaqA(e.target.value)} placeholder="Open the chat button at the bottom of any help page."/></label>
    <label>Category<input value={faqCategory} onChange={e=>setFaqCategory(e.target.value)}/></label>
    <button className="desk-primary" disabled={!faqQ.trim()||!faqA.trim()} onClick={()=>{void post('/cx/chat/answer-hub/faqs',{group_id:groupId,question:faqQ.trim(),answer:faqA.trim(),category:faqCategory.trim()||'General',published:true});setFaqQ('');setFaqA('')}}>Add FAQ</button>
   </div>
   <h3>Help articles in chat</h3>
   <p className="kb29-hint">These are the same articles as the knowledge base — read live, not copied. Publish or revoke an article in the KB and chat sees the same change.</p>
   <ul className="kb29-list">{hub.map(a=><li key={a.id}><strong>{a.title}</strong> — {a.category} · {a.visibility}</li>)}</ul>
   {!hub.length&&<p className="kb29-hint">No published help articles yet.</p>}
  </>}
  {tab==='bots'&&<>
   <ul className="kb29-list">{bots.map(b=><li key={b.id}><strong>{b.name}</strong> — {b.steps.length} steps · {b.published?'published':'draft'}</li>)}</ul>
   {!bots.length&&<p className="kb29-hint">No bots yet. A bot answers visitor questions from the knowledge base first (keyword matching), then through the copilot provider — no live model is called.</p>}
   <div className="kb29-form"><h3>New bot</h3>
    <p className="kb29-hint">A starter bot greets the visitor, searches the knowledge base for their question, and offers to raise a ticket. Edit its steps after creating it — the full flow editor is a follow-up (see README).</p>
    <label>Name<input value={botName} onChange={e=>setBotName(e.target.value)} placeholder="Help bot"/></label>
    <button className="desk-primary" disabled={!botName.trim()} onClick={()=>{void post('/cx/chat/bots',{group_id:groupId,name:botName.trim(),steps:[{id:'greet',kind:'message',text:'Hello! How can I help?',next:'search'},{id:'search',kind:'kb_search',next:'offer'},{id:'offer',kind:'question',text:'Did that answer help?',next:'ticket'},{id:'ticket',kind:'create_ticket',next:'end'},{id:'end',kind:'end'}]});setBotName('')}}>Create starter bot</button>
   </div>
  </>}
 </div>
}
