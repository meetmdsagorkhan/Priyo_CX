import {formatDateTime} from './datetime'
// Setup › Import (local core only): copy Zendesk history in. Zendesk is only read (the server sends GET requests only),
// nothing is sent to customers, and a re-run or catch-up never makes a second copy. Every value is entered here.
import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Eye,Pause,Play,RefreshCw,RotateCcw,Undo2} from 'lucide-react'
import {api} from './types'
import {Field,Section,SetupNote,Toggle} from './SetupShared'
import {IMPORT_SECTION,useRunner,useTunables} from './SetupChannels'

type Department={id:number;name:string;active:boolean}
type Check={ok?:boolean;error?:string;user?:string;role?:string;tickets?:number|null;groups?:{id:number;name:string}[];checked_at?:string}
type Settings={url?:string;email?:string;start_date?:string;default_group_id?:number;group_map?:Record<string,number>;private_notes?:boolean;attachments?:boolean;follow_changes?:boolean;follow_minutes?:number}
type Source={id:number;settings:Settings;has_token:boolean;state:'draft'|'running'|'paused'|'done'|'failed';phase:string;counts:Record<string,number>;waiting:number;failed:number;started:boolean;missing:string[];last_error:string;last_check:Check;next_run_at:string|null;started_at:string|null;finished_at:string|null;updated_at:string|null}
type DryRun={writes:number;reconciled:boolean;note:string;organizations:Record<string,number>;users:Record<string,number>;tickets:Record<string,number|Record<string,number>>;group_mapping:{zendesk_group_id:number|null;tickets:number;department:string|null;mapped:boolean}[];default_department:string|null}
type Failure={kind:string;zendesk_id:string;subject:string;reason:string;attempts:number}
type Form={url:string;email:string;token:string;start_date:string;default_group_id:number;group_map:Record<string,number>;private_notes:boolean;attachments:boolean;follow_changes:boolean;follow_minutes:number}

const STATE_LABEL:Record<Source['state'],string>={draft:'Not started',running:'Importing',paused:'Paused',done:'Finished',failed:'Stopped'}
const PHASE_LABEL:Record<string,string>={organizations:'Reading organisations',users:'Reading people',tickets:'Copying tickets'}
function when(value:string|null|undefined){if(!value)return '—';return formatDateTime(value,{labelled:true})}
function formOf(s:Source|null,departments:Department[]):Form{
 const v=s?.settings||{}
 return {url:v.url||'',email:v.email||'',token:'',start_date:v.start_date||'',default_group_id:v.default_group_id||departments[0]?.id||0,group_map:v.group_map||{},
  private_notes:v.private_notes??true,attachments:v.attachments??true,follow_changes:v.follow_changes??false,follow_minutes:v.follow_minutes??15}
}

function Progress({s}:{s:Source}){
 const c=s.counts||{}
 const rows:[string,number][]=[['Tickets copied',c.tickets||0],['Tickets updated by catch-up',c.tickets_updated||0],['Messages and notes',c.comments||0],['Files',c.files||0],['Customers created',c.customers||0],['Organisations created',c.organizations||0],['Tickets waiting',s.waiting],['Tickets that failed',s.failed],['Files not copied',c.file_warnings||0]]
 return<dl className="cx-import-counts">{rows.map(([label,n])=><div key={label}><dt>{label}</dt><dd>{n.toLocaleString()}</dd></div>)}</dl>
}

export default function SetupImport(){
 const [departments,setDepartments]=useState<Department[]>([])
 const [admin,setAdmin]=useState<boolean|null>(null)
 const [source,setSource]=useState<Source|null|undefined>(undefined)
 const [keyOk,setKeyOk]=useState(true)
 const [form,setForm]=useState<Form|null>(null)
 const [failures,setFailures]=useState<Failure[]|null>(null)
 const [dryRun,setDryRun]=useState<DryRun|null>(null)
 const [removed,setRemoved]=useState<Record<string,number>|null>(null)
 const {busy,run,setNotice,feedback}=useRunner()
 const tunables=useTunables()
 const load=useCallback(async()=>{const r=await api<{zendesk:Source|null;secret_key_configured:boolean}>('/core/imports');setSource(r.zendesk);setKeyOk(r.secret_key_configured);return r.zendesk},[])
 useEffect(()=>{api<{departments:Department[]}>('/core/staff').then(r=>{const active=r.departments.filter(d=>d.active);setDepartments(active);setAdmin(true);void run(async()=>{const s=await load();setForm(formOf(s,active))})}).catch(()=>setAdmin(false))},[load,run])
 // While it runs, show progress as it happens.
 useEffect(()=>{if(source?.state!=='running')return;const t=setInterval(()=>{void load().catch(()=>undefined)},5000);return()=>clearInterval(t)},[source?.state,load])
 if(admin===null)return<div className="cx-setup-page"><LoadingState label="Loading…"/></div>
 if(!admin)return<div className="cx-setup-page"><SetupNote>The import is managed by administrators.</SetupNote></div>
 if(source===undefined||form===null)return<div className="cx-setup-page">{feedback}<LoadingState label="Loading the import…"/></div>
 const set=(patch:Partial<Form>)=>setForm({...form,...patch})
 const locked=!!source?.started
 const running=source?.state==='running'
 const groups=source?.last_check?.groups||[]
 function save(){void run(async()=>{
  const body:Record<string,unknown>={url:form!.url,email:form!.email,default_group_id:form!.default_group_id,group_map:form!.group_map,private_notes:form!.private_notes,attachments:form!.attachments,follow_changes:form!.follow_changes,follow_minutes:form!.follow_minutes,start_date:form!.start_date}
  if(locked){delete body.url;delete body.start_date}
  if(form!.token.trim())body.token=form!.token.trim()
  const s=await api<Source>('/core/imports/zendesk','PUT',body);setSource(s);setForm({...formOf(s,departments)});setNotice('Saved.')})}
 const act=(path:string,done:string)=>void run(async()=>{await api(`/core/imports/${source!.id}/${path}`,'POST',{});setNotice(done);await load()})
 return<div className="cx-setup-page">
  {!keyOk?<SetupNote>Secret storage is not switched on for this workspace yet, so the API token cannot be saved. Ask an administrator to switch it on.</SetupNote>:null}
  {departments.length===0?<SetupNote>Add a department under Setup › Helpdesk first: imported tickets go to a department.</SetupNote>:null}
  {feedback}
  <Section title="Zendesk connection" blurb="Priyo Helpdesk reads your Zendesk through its API with an agent’s API token. It never changes anything in Zendesk and never emails or messages a customer.">
   <ol className="cx-setup-steps">
    <li>In Zendesk Admin Center › Apps and integrations › Zendesk API, turn on token access and add an API token.</li>
    <li>Enter the address, the email of the agent or administrator who owns the token, and the token, then save.</li>
    <li>Check the connection, choose where each Zendesk group goes, then start.</li>
   </ol>
   <form className="cx-setup-form" onSubmit={e=>{e.preventDefault();save()}}>
    <Field label="Zendesk address" hint={locked?'Fixed once records were copied, so nothing is copied twice from two places.':'For example yourcompany.zendesk.com'}><input required disabled={locked} value={form.url} placeholder="yourcompany.zendesk.com" onChange={e=>set({url:e.target.value})}/></Field>
    <Field label="Sign-in email" hint="The Zendesk agent or administrator who owns the API token."><input required type="email" value={form.email} onChange={e=>set({email:e.target.value})}/></Field>
    <Field label="API token" hint={(source?.has_token?'A token is stored. Leave empty to keep it. ':'')+'Stored encrypted; never shown again.'}><input type="password" autoComplete="new-password" value={form.token} required={!source?.has_token} onChange={e=>set({token:e.target.value})}/></Field>
    <Field label="Tickets created from (optional)" hint={locked?'Fixed once the import has begun.':'Leave empty to copy all tickets, or give a date (YYYY-MM-DD) to start from.'}><input type="date" disabled={locked} value={form.start_date} onChange={e=>set({start_date:e.target.value})}/></Field>
    <Field label="Department for imported tickets" hint="Used for any Zendesk group not mapped below."><select value={form.default_group_id} onChange={e=>set({default_group_id:Number(e.target.value)})}>{departments.map(d=><option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
    {groups.length?<fieldset className="cx-import-map"><legend>Zendesk groups</legend>{groups.map(g=><Field key={g.id} label={g.name}><select value={form.group_map[String(g.id)]||0} onChange={e=>{const map={...form.group_map};const v=Number(e.target.value);if(v)map[String(g.id)]=v;else delete map[String(g.id)];set({group_map:map})}}><option value={0}>Default department</option>{departments.map(d=><option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>)}</fieldset>
     :<SetupNote>Check the connection to list your Zendesk groups and choose a department for each.</SetupNote>}
    <Toggle checked={form.private_notes} onChange={v=>set({private_notes:v})} label="Copy internal notes (they stay internal here)"/>
    <Toggle checked={form.attachments} onChange={v=>set({attachments:v})} label="Copy attached files (up to the attachment size limit in Setup › Channels › Advanced)"/>
    <Toggle checked={form.follow_changes} onChange={v=>set({follow_changes:v})} label="After the first import, keep bringing in new and changed tickets"/>
    {form.follow_changes?<Field label="Look for changes every (minutes)"><input type="number" min={5} max={1440} value={form.follow_minutes} onChange={e=>set({follow_minutes:Number(e.target.value)})}/></Field>:null}
    <div className="cx-setup-row-actions"><button className="cx-setup-primary" type="submit" disabled={busy||!departments.length||(running&&!!source)}>{busy?'Saving…':'Save'}</button>{running?<small>Pause the import to change its settings.</small>:null}</div>
   </form>
  </Section>
  {source?<Section title="Import" blurb="Imports a little at a time in the background, so the helpdesk keeps working. You can leave this page; pausing and starting again continues where it stopped.">
   {source.missing.length?<SetupNote>Still needed: {source.missing.join(', ')}.</SetupNote>:null}
   {source.last_check?.checked_at?<p role="status" className={source.last_check.ok?'cx-setup-notice':'cx-setup-error'}>Check {when(source.last_check.checked_at)}: {source.last_check.ok?`signed in as ${source.last_check.user} (${source.last_check.role})${source.last_check.tickets!=null?` · ${source.last_check.tickets.toLocaleString()} tickets in Zendesk`:''}`:source.last_check.error}</p>:null}
   <p role="status"><strong>{STATE_LABEL[source.state]}</strong>{running&&source.phase?` — ${PHASE_LABEL[source.phase]||source.phase}`:''}{source.state==='done'&&source.next_run_at?` · next look for changes ${when(source.next_run_at)}`:''}{running&&source.next_run_at?` · Zendesk asked us to wait; continuing ${when(source.next_run_at)}`:''}</p>
   {source.last_error?<p className="cx-setup-error" role="alert">{source.last_error}</p>:null}
   <Progress s={source}/>
   {removed?<div role="status"><h4>Rolled back</h4><dl className="cx-import-counts">{[['Tickets removed',removed.tickets||0],['Customers removed',removed.customers||0],['Organisations removed',removed.organizations||0],['Import links cleared',removed.links||0]].map(([label,n])=><div key={label as string}><dt>{label}</dt><dd>{Number(n).toLocaleString()}</dd></div>)}</dl></div>:null}
   {dryRun?<div role="status"><h4>Dry run — nothing was written (writes: {dryRun.writes})</h4>
    <dl className="cx-import-counts">{([['Organisations seen',dryRun.organizations.seen],['Organisations to create',dryRun.organizations.create],['Organisations already here',dryRun.organizations.already],['Organisations skipped',dryRun.organizations.skipped],['People seen',dryRun.users.seen],['Customers to create',dryRun.users.customers_create],['Staff matched',dryRun.users.staff_matched],['Staff unmatched',dryRun.users.staff_unmatched],['People already here',dryRun.users.already],['Tickets seen',dryRun.tickets.seen],['Tickets to create',dryRun.tickets.create],['Tickets to update',dryRun.tickets.update],['Tickets skipped',dryRun.tickets.skipped]] as [string,number][]).map(([label,n])=><div key={label as string}><dt>{label}</dt><dd>{Number(n||0).toLocaleString()}</dd></div>)}</dl>
    <p>{dryRun.reconciled?'Counts reconcile: seen = create + update/already + skipped.':'Counts do not reconcile — check before importing.'} Default department: {dryRun.default_department||'none chosen'}.</p>
    {dryRun.group_mapping.length?<ul className="cx-setup-list">{dryRun.group_mapping.map(g=><li key={String(g.zendesk_group_id)}><strong>Zendesk group {g.zendesk_group_id??'none'}</strong><span>{g.tickets.toLocaleString()} tickets → {g.department||'no department'}{g.mapped?' (mapped)':' (default)'}</span></li>)}</ul>:null}
    <p>{dryRun.note}</p></div>:null}
   <p className="cx-setup-subtitle">Started {when(source.started_at)} · last finished {when(source.finished_at)}</p>
   <div className="cx-setup-row-actions">
    <button type="button" disabled={busy} onClick={()=>void run(async()=>{const r=await api<Check>(`/core/imports/${source.id}/check`,'POST',{});setNotice(r.ok?'Connected to Zendesk.':'Check failed: '+(r.error||''));await load()})}><RefreshCw size={14}/>Check connection</button>
    <button type="button" disabled={busy||source.missing.length>0} onClick={()=>void run(async()=>{setDryRun(await api<DryRun>(`/core/imports/${source.id}/dry-run`,'POST',{}));setNotice('Dry run finished. Nothing was written.')})}><Eye size={14}/>Dry run (preview counts)</button>
    <button type="button" className="cx-danger-action" disabled={busy||running||!source.started} title={running?'Pause the import before rolling it back':!source.started?'Nothing has been imported yet':undefined} onClick={()=>{if(!window.confirm('Roll back this import? Imported tickets are removed here, and import-created customers and organisations are removed when nothing else uses them. Matched staff are never deleted. Zendesk is not changed.'))return;void run(async()=>{const r=await api<{removed:Record<string,number>}>(`/core/imports/${source.id}/rollback`,'POST',{});setRemoved(r.removed);setDryRun(null);setNotice('Import rolled back.');await load()})}}><Undo2 size={14}/>Roll back import</button>
    {running?<button type="button" disabled={busy} onClick={()=>act('pause','Paused. Start again to continue where it stopped.')}><Pause size={14}/>Pause</button>
     :<button className="cx-setup-primary" type="button" disabled={busy||source.missing.length>0||!source.last_check?.ok} onClick={()=>{if(source.state==='draft'&&!window.confirm('Start copying from Zendesk now? Zendesk is only read; nobody is contacted.'))return;act('start',source.state==='done'?'Looking for changes now.':'Started.')}}><Play size={14}/>{source.state==='draft'?'Start import':source.state==='done'?'Catch up now':'Continue'}</button>}
    {source.failed?<button type="button" disabled={busy} onClick={()=>void run(async()=>{const r=await api<{retrying:number}>(`/core/imports/${source.id}/retry`,'POST',{});setNotice(`${r.retrying} ticket(s) will be tried again.`);await load()})}><RotateCcw size={14}/>Try failed tickets again</button>:null}
   </div>
   {source.failed?<details onToggle={e=>{if((e.target as HTMLDetailsElement).open)void run(async()=>setFailures((await api<{items:Failure[]}>(`/core/imports/${source.id}/failures`)).items))}}><summary>Tickets that failed ({source.failed})</summary>
    {failures===null?<LoadingState label="Loading…"/>:failures.length===0?<EmptyState compact title="None."/>:<ul className="cx-setup-list">{failures.map(f=><li key={f.kind+f.zendesk_id}><strong>Zendesk #{f.zendesk_id}{f.subject?' — '+f.subject:''}</strong><span>{f.reason} (tried {f.attempts} times)</span></li>)}</ul>}
   </details>:null}
  </Section>:<Section title="Import"><EmptyState compact title="Save the Zendesk connection to begin."/></Section>}
  <Section title="Speed" blurb="How hard the import uses your Zendesk API allowance. Lower numbers are slower but leave more for your Zendesk agents.">
   {tunables.feedback}
   {tunables.items===null?<LoadingState label="Loading…"/>:<ul className="cx-setup-list">{tunables.items.filter(i=>i.section===IMPORT_SECTION).map(tunables.row)}</ul>}
  </Section>
 </div>
}
