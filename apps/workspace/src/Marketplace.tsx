import {useEffect,useState} from 'react'
import {Bot,Phone,Plug,Plus,Power,Puzzle,Search,Sparkles,Trash2,Workflow,X,Zap} from 'lucide-react'
import {api} from './types'
import type {User} from './types'
import {canInstallHere,extensionActionLabel,installedFirst,filterExtensions,installStatusLabel,parseAnomalySeries,pricingLabel,ziaCapabilityState} from './ecosystemHelpers'
import type {CategoryEntry,ExtensionEntry} from './ecosystemHelpers'
// Increment 27: Marketplace & integrations. Priyo's own ecosystem screens —
// browse the extension catalogue, connect integrations on the test transport,
// search the telephony registry, draft automation recipes, and use Zia.
// This panel is wired into the workspace at push time (route + navigation,
// see increment-27/README.md). Nothing here contacts a live provider, takes
// a payment, or claims a live connection: extensions are registry entries,
// integrations run test-fake adapters, recipes are stored drafts that never
// execute, and Zia runs on the deterministic provider until the user chooses
// a live model and supplies credentials + a data-handling policy.
type Integration={integration:string;label:string;family:string;status:string;health:string;health_reason:string;transport:string;live_qualified:boolean;account_label:string|null;secret_ref:string|null;webhook_configured:boolean;enabled:boolean;user_supply:string[];notes:string;test_actions:{id:string;label:string}[]}
type Telephony={id:string;name:string;category:string;action:string;pricing_model:string;source:string;summary:string;features:string[];install_status:string}
type Trigger={id:string;label:string;source:string;event:string;fields:string[];status:string;provided_by:string;note:string}
type ActionParam={name:string;type:string;required:boolean;help:string}
type Action={id:string;label:string;kind:string;params:ActionParam[];status:string;provided_by:string;note:string}
type Recipe={id:string;name:string;trigger_id:string;actions:{action_id:string;params:Record<string,unknown>}[];enabled:boolean;execution:string;status:string;warnings:string[];created_at:string}
type ZiaCapability={id:string;label:string;detail:string;status:string;provider:string|null;note?:string}
type ZiaStatus={enabled:boolean;provider:string;capabilities:ZiaCapability[];live_provider:string|null;live_qualified:boolean;live_qualification_needs:string[]}
type Tab='extensions'|'integrations'|'telephony'|'automation'|'zia'
const tabs:{id:Tab;label:string;icon:typeof Puzzle}[]=[
 {id:'extensions',label:'Extensions',icon:Puzzle},
 {id:'integrations',label:'Integrations',icon:Plug},
 {id:'telephony',label:'Telephony',icon:Phone},
 {id:'automation',label:'Automation',icon:Workflow},
 {id:'zia',label:'Assistant',icon:Sparkles},
]
export default function Marketplace({user,preview}:{user:User;preview:boolean}){
 const [tab,setTab]=useState<Tab>('extensions')
 const [notice,setNotice]=useState('')
 const [error,setError]=useState('')
 const [categories,setCategories]=useState<CategoryEntry[]>([])
 const [extensions,setExtensions]=useState<ExtensionEntry[]>([])
 const [extLoading,setExtLoading]=useState(true)
 const [extCategory,setExtCategory]=useState('')
 const [extQuery,setExtQuery]=useState('')
 const [selectedExt,setSelectedExt]=useState<ExtensionEntry|null>(null)
 const [integrations,setIntegrations]=useState<Integration[]>([])
 const [intFamily,setIntFamily]=useState('')
 const [selectedInt,setSelectedInt]=useState<Integration|null>(null)
 const [connectTransport,setConnectTransport]=useState('test-fake')
 const [connectLabel,setConnectLabel]=useState('')
 const [connectSecret,setConnectSecret]=useState('')
 const [testResult,setTestResult]=useState('')
 const [telephony,setTelephony]=useState<Telephony[]>([])
 const [telQuery,setTelQuery]=useState('')
 const [telSource,setTelSource]=useState('')
 const [telTotal,setTelTotal]=useState(0)
 const [telPage,setTelPage]=useState(0)
 const [triggers,setTriggers]=useState<Trigger[]>([])
 const [actions,setActions]=useState<Action[]>([])
 const [recipes,setRecipes]=useState<Recipe[]>([])
 const [recipeName,setRecipeName]=useState('')
 const [recipeTrigger,setRecipeTrigger]=useState('ticket.created')
 const [recipeActions,setRecipeActions]=useState<string[]>([])
 const [recipeParams,setRecipeParams]=useState<Record<string,Record<string,string>>>({})
 const [ziaStatus,setZiaStatus]=useState<ZiaStatus|null>(null)
 const [ziaTitle,setZiaTitle]=useState('')
 const [ziaBody,setZiaBody]=useState('')
 const [ziaResult,setZiaResult]=useState('')
 const [ziaSeries,setZiaSeries]=useState('2026-12-01:12\n2026-12-02:11\n2026-12-03:13\n2026-12-04:10\n2026-12-05:12')
 const [ziaQuestion,setZiaQuestion]=useState('')
 const [ziaSourceTitle,setZiaSourceTitle]=useState('')
 const [ziaSourceExcerpt,setZiaSourceExcerpt]=useState('')
 const [busy,setBusy]=useState(false)
 const [confirmInstall,setConfirmInstall]=useState<{kind:'extension'|'telephony';id:string;name:string;pricing:string}|null>(null)
 const filteredExt=installedFirst(filterExtensions(extensions,extCategory,extQuery))
 async function loadExtensions(){setExtLoading(true);setError('');try{
  const [cats,exts]=await Promise.all([api<{items:CategoryEntry[]}>('/ecosystem/extensions/categories'),api<{items:ExtensionEntry[];total:number}>('/ecosystem/extensions')])
  setCategories(cats.items);setExtensions(exts.items)
 }catch(e){setError((e as Error).message)}finally{setExtLoading(false)}}
 async function loadIntegrations(){try{
  const data=await api<{items:Integration[];total:number}>(`/ecosystem/integrations${intFamily?`?family=${intFamily}`:''}`)
  setIntegrations(data.items)
 }catch(e){setError((e as Error).message)}}
 async function loadTelephony(page:number,query:string=telQuery,source:string=telSource){try{
  const data=await api<{items:Telephony[];total:number}>(`/ecosystem/telephony?q=${encodeURIComponent(query)}${source?`&source=${source}`:''}&limit=50&offset=${page*50}`)
  setTelephony(data.items);setTelTotal(data.total);setTelPage(page)
 }catch(e){setError((e as Error).message)}}
 async function installTelephony(provider:Telephony){
  setBusy(true);setError('');try{
   const updated=await api<Telephony>(`/ecosystem/telephony/${provider.id}/install`,'POST',{})
   setTelephony(all=>all.map(p=>p.id===provider.id?{...p,install_status:updated.install_status}:p))
   setNotice(`${provider.name} installed. That records your choice — the provider account itself still needs live qualification, and no provider was contacted.`)
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function setTelephonyStatus(provider:Telephony,status:'installed'|'disabled'){
  setBusy(true);setError('');try{
   const updated=await api<Telephony>(`/ecosystem/telephony/${provider.id}/${status==='installed'?'enable':'disable'}`,'POST',{})
   setTelephony(all=>all.map(p=>p.id===provider.id?{...p,install_status:updated.install_status}:p))
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function uninstallTelephony(provider:Telephony){
  setBusy(true);setError('');try{
   await api(`/ecosystem/telephony/${provider.id}/uninstall`,'POST',{})
   setTelephony(all=>all.map(p=>p.id===provider.id?{...p,install_status:'not_installed'}:p))
   setNotice(`${provider.name} removed.`)
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function loadAutomation(){try{
  const [trig,acts,recs]=await Promise.all([api<{items:Trigger[]}>('/ecosystem/automation/triggers'),api<{items:Action[]}>('/ecosystem/automation/actions'),api<{items:Recipe[]}>('/ecosystem/automation/recipes')])
  setTriggers(trig.items);setActions(acts.items);setRecipes(recs.items)
 }catch(e){setError((e as Error).message)}}
 async function loadZia(){try{setZiaStatus(await api<ZiaStatus>('/ecosystem/zia/status'))}catch(e){setError((e as Error).message)}}
 useEffect(()=>{void loadExtensions()},[])
 useEffect(()=>{if(tab==='integrations')void loadIntegrations()},[tab,intFamily])
 useEffect(()=>{if(tab==='telephony')void loadTelephony(0)},[tab])
 useEffect(()=>{if(tab==='automation')void loadAutomation()},[tab])
 useEffect(()=>{if(tab==='zia')void loadZia()},[tab])
 async function confirmInstallNow(){
  if(!confirmInstall||busy)return
  const target=confirmInstall;setConfirmInstall(null)
  if(target.kind==='extension'){const entry=extensions.find(e=>e.id===target.id);if(entry)void installExtension(entry)}
  else{const provider=telephony.find(p=>p.id===target.id);if(provider)void installTelephony(provider)}
 }
 async function installExtension(entry:ExtensionEntry){
  if(!canInstallHere(entry.action)){setError(`${entry.name} is ${extensionActionLabel(entry.action)} in the catalogue. Purchase or sign-up happens on the provider's site — this registry never takes payment.`);return}
  setBusy(true);setError('');try{
   const updated=await api<ExtensionEntry>(`/ecosystem/extensions/${entry.id}/install`,'POST',{})
   setExtensions(all=>all.map(e=>e.id===entry.id?{...e,install_status:updated.install_status}:e))
   setSelectedExt({...entry,install_status:updated.install_status})
   setNotice(`${entry.name} installed. It is a registry entry — nothing live was connected.`)
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function setExtensionStatus(entry:ExtensionEntry,status:'installed'|'disabled'){
  setBusy(true);setError('');try{
   const updated=await api<ExtensionEntry>(`/ecosystem/extensions/${entry.id}/${status==='installed'?'enable':'disable'}`,'POST',{})
   setExtensions(all=>all.map(e=>e.id===entry.id?{...e,install_status:updated.install_status}:e))
   setSelectedExt({...entry,install_status:updated.install_status})
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function uninstallExtension(entry:ExtensionEntry){
  setBusy(true);setError('');try{
   await api(`/ecosystem/extensions/${entry.id}/uninstall`,'POST',{})
   setExtensions(all=>all.map(e=>e.id===entry.id?{...e,install_status:'not_installed'}:e))
   setSelectedExt({...entry,install_status:'not_installed'})
   setNotice(`${entry.name} removed.`)
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function connectIntegration(entry:Integration){
  setBusy(true);setError('');setTestResult('');try{
   const updated=await api<Integration>(`/ecosystem/integrations/${entry.integration}/connect`,'POST',{transport:connectTransport,account_label:connectLabel.trim()||null,secret_ref:connectSecret.trim()||null,webhook_configured:false})
   setIntegrations(all=>all.map(i=>i.integration===entry.integration?updated:i))
   setSelectedInt(updated)
   setNotice(connectTransport==='live'?`${entry.label} recorded as pending live — nothing was connected.`:`${entry.label} connected on the test transport. Nothing live was contacted.`)
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function disconnectIntegration(entry:Integration){
  setBusy(true);setError('');try{
   const updated=await api<Integration>(`/ecosystem/integrations/${entry.integration}/disconnect`,'POST',{})
   setIntegrations(all=>all.map(i=>i.integration===entry.integration?updated:i))
   setSelectedInt(updated)
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function runTestAction(entry:Integration,actionId:string){
  setBusy(true);setError('');try{
   const result=await api<{result:Record<string,unknown>;live:boolean}>(`/ecosystem/integrations/${entry.integration}/test-action`,'POST',{action_id:actionId,payload:{}})
   setTestResult(`Sample result for ${actionId}: ${JSON.stringify(result.result)} — test transport only, not live data.`)
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function saveRecipe(){
  if(!recipeName.trim()||!recipeActions.length||busy)return
  setBusy(true);setError('');try{
   const created=await api<Recipe>('/ecosystem/automation/recipes','POST',{name:recipeName.trim(),trigger_id:recipeTrigger,actions:recipeActions.map(id=>({action_id:id,params:recipeParams[id]||{}}))})
   setRecipes(all=>[created,...all]);setRecipeName('');setRecipeActions([]);setRecipeParams({})
   setNotice(created.warnings.length?`Recipe saved as a draft. It will not run: ${created.warnings.join(' ')}`:'Recipe saved as a draft. Recipes do not execute until the workflow engine lands.')
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function toggleRecipe(recipe:Recipe){
  setBusy(true);setError('');try{
   const updated=await api<Recipe>(`/ecosystem/automation/recipes/${recipe.id}/toggle`,'POST',{})
   setRecipes(all=>all.map(r=>r.id===recipe.id?updated:r))
   setNotice(updated.enabled?'Recipe enabled — it still will not run until the workflow engine lands.':'Recipe disabled.')
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function testRecipe(recipe:Recipe){
  setBusy(true);setError('');try{
   const dry=await api<{valid:boolean;errors:string[];warnings:string[];executed:boolean}>(`/ecosystem/automation/recipes/${recipe.id}/test`,'POST',{})
   setNotice(dry.valid?`Dry run passed — nothing executed. ${dry.warnings.join(' ')}`:`Dry run found problems: ${dry.errors.join(' ')}`)
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function ziaEnable(enable:boolean){
  setBusy(true);setError('');try{
   const updated=await api<{enabled:boolean;provider:string}>(`/ecosystem/zia/${enable?'enable':'disable'}`,'POST',enable?{}:{})
   setNotice(enable?`Assistant enabled on the ${updated.provider} provider. No live model is involved.`:'Assistant disabled.')
   await loadZia()
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function ziaCall(path:string,body:Record<string,unknown>,render:(data:Record<string,unknown>)=>string){
  if(busy)return;setBusy(true);setError('');setZiaResult('');try{
   const data=await api<Record<string,unknown>>(path,'POST',body)
   setZiaResult(render(data))
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 function ziaAsk(path:string){
  const sources=ziaSourceTitle.trim()&&ziaSourceExcerpt.trim()?[{id:'pasted-1',title:ziaSourceTitle.trim(),excerpt:ziaSourceExcerpt.trim()}]:[]
  void ziaCall(path,{question:ziaQuestion.trim(),sources},data=>`Grounded: ${String(data.grounded)} — ${(data.problems as string[]).join('; ')||'every citation resolves to a supplied source.'}\n\n${String(data.draft||'')}`)
 }
 return <div className="eco-page">
  <header className="desk-module-heading"><div><h1>Marketplace &amp; integrations</h1><p>Extensions, connectors, telephony, automation and Assistant — everything Priyo connects to, in one place. Nothing here is live-connected. Signed in as {user.name}.</p></div>{preview&&<span className="desk-sample">Sample workspace</span>}</header>
  {notice&&<p className="desk-toast" role="status">{notice} <button type="button" className="desk-icon" aria-label="Dismiss notice" onClick={()=>setNotice('')}><X size={13}/></button></p>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {confirmInstall&&<div className="eco-confirm" role="alert"><p><strong>Install {confirmInstall.name}?</strong> This records the choice in the registry only — nothing live is connected and no provider is contacted. {confirmInstall.pricing}.{confirmInstall.pricing.startsWith('Paid')?' Purchase happens on the provider’s site — this registry never takes payment.':''}</p><div className="eco-actions"><button type="button" className="desk-primary" disabled={busy} onClick={()=>void confirmInstallNow()}><Plus size={14}/>Confirm install</button><button type="button" className="desk-secondary" onClick={()=>setConfirmInstall(null)}>Cancel</button></div></div>}
  <nav className="eco-tabs" aria-label="Ecosystem sections">
   {tabs.map(t=>{const Icon=t.icon;return <button key={t.id} type="button" className={tab===t.id?'eco-tab selected':'eco-tab'} aria-current={tab===t.id?'page':undefined} onClick={()=>setTab(t.id)}><Icon size={15}/>{t.label}</button>})}
  </nav>
  {tab==='extensions'&&<section aria-label="Extensions">
   <div className="eco-filters"><label>Category<select value={extCategory} onChange={e=>setExtCategory(e.target.value)}><option value="">All categories</option>{categories.map(c=><option key={c.name} value={c.name}>{c.name} ({c.registry_count})</option>)}</select></label>
   <label className="eco-search"><Search size={14}/><input value={extQuery} onChange={e=>setExtQuery(e.target.value)} placeholder="Search extensions…" aria-label="Search extensions"/></label></div>
   <p className="eco-hint">Browse by category, then install, buy or activate. Prices are never listed here — Zoho's marketplace prices were not opened per extension, so this registry records the pricing model only. Paid and external extensions are never installed from here.</p>
   {extLoading?<p role="status">Loading extensions…</p>:filteredExt.length===0?<p className="eco-empty">No extensions match that search.</p>:<div className="eco-grid">
    {filteredExt.map(e=><article key={e.id} className="eco-card"><header><h3>{e.name}</h3>{e.provider?<span className="eco-provider">by {e.provider}</span>:null}</header><p>{e.summary}</p><footer><span>{e.category}</span><span>{extensionActionLabel(e.action)} · {pricingLabel(e.pricing_model)}</span><span>{installStatusLabel(e.install_status)}</span></footer><button type="button" className="desk-secondary" onClick={()=>setSelectedExt(e)}>Details</button></article>)}
   </div>}
   {selectedExt&&<section className="eco-detail" aria-label="Extension details"><header><h2>{selectedExt.name}</h2>{selectedExt.provider?<span className="eco-provider">by {selectedExt.provider}</span>:null}<button type="button" className="desk-icon" aria-label="Close details" onClick={()=>setSelectedExt(null)}><X size={14}/></button></header>
    <p>{selectedExt.summary}</p>
    <dl><dt>Category</dt><dd>{selectedExt.category}</dd>{selectedExt.provider?<><dt>Provider</dt><dd>{selectedExt.provider} — a third-party integration, not a Priyo product.</dd></>:null}<dt>Action</dt><dd>{extensionActionLabel(selectedExt.action)}</dd><dt>Pricing</dt><dd>{pricingLabel(selectedExt.pricing_model)}</dd><dt>Status</dt><dd>{installStatusLabel(selectedExt.install_status)}</dd></dl>
    {selectedExt.integration&&<p className="eco-hint">Connected through the {selectedExt.integration} integration — see the Integrations tab for its connection and live-qualification needs.</p>}
    <div className="eco-actions">
     {selectedExt.install_status==='not_installed'
      ?<button type="button" className="desk-primary" disabled={busy||!canInstallHere(selectedExt.action)} onClick={()=>setConfirmInstall({kind:'extension',id:selectedExt.id,name:selectedExt.name,pricing:pricingLabel(selectedExt.pricing_model)})}><Plus size={14}/>{extensionActionLabel(selectedExt.action)}</button>
      :<><button type="button" className="desk-secondary" disabled={busy} onClick={()=>void setExtensionStatus(selectedExt,selectedExt.install_status==='installed'?'disabled':'installed')}><Power size={14}/>{selectedExt.install_status==='installed'?'Disable':'Enable'}</button>
      {selectedExt.integration&&<button type="button" className="desk-secondary" onClick={()=>{setTab('integrations');setSelectedExt(null)}}>Configure</button>}<button type="button" className="desk-secondary" disabled={busy} onClick={()=>void uninstallExtension(selectedExt)}><Trash2 size={14}/>Remove</button></>}
     {!canInstallHere(selectedExt.action)&&<p className="eco-hint">Purchase or sign-up happens on the provider's site. This registry never takes payment.</p>}
    </div>
   </section>}
  </section>}
  {tab==='integrations'&&<section aria-label="Integrations">
   <div className="eco-filters"><label>Family<select value={intFamily} onChange={e=>setIntFamily(e.target.value)}><option value="">All integrations</option><option value="priyo_product">Priyo products</option><option value="third_party">Third-party</option></select></label></div>
   <p className="eco-hint">Every connector runs on the test transport with a canned test action. A live connection needs the supplies listed per integration — and a live qualification run. No integration here is live-connected.</p>
   <div className="eco-layout"><div className="eco-list" role="list">
    {integrations.map(i=><button key={i.integration} type="button" role="listitem" className={selectedInt?.integration===i.integration?'eco-row selected':'eco-row'} onClick={()=>{setSelectedInt(i);setTestResult('')}}><span><strong>{i.label}</strong><small>{i.family==='priyo_product'?'Priyo product':'Third-party'} · {i.status}{i.live_qualified?' · live qualified':''}</small></span></button>)}
   </div>
   {selectedInt&&<section className="eco-detail" aria-label="Integration details"><header><h2>{selectedInt.label}</h2><button type="button" className="desk-icon" aria-label="Close details" onClick={()=>setSelectedInt(null)}><X size={14}/></button></header>
    <p>{selectedInt.notes}</p>
    <dl><dt>Status</dt><dd>{selectedInt.status} ({selectedInt.health})</dd><dt>Transport</dt><dd>{selectedInt.transport}</dd><dt>Live qualified</dt><dd>{selectedInt.live_qualified?'Yes':'No'}</dd></dl>
    <h3>What live qualification still needs</h3><ul>{selectedInt.user_supply.map((item,idx)=><li key={idx}>{item}</li>)}</ul>
    <h3>Test actions</h3><div className="eco-actions">{selectedInt.test_actions.map(a=><button key={a.id} type="button" className="desk-secondary" disabled={busy||selectedInt.status!=='connected_test'} onClick={()=>void runTestAction(selectedInt,a.id)}><Zap size={13}/>{a.label}</button>)}</div>
    {selectedInt.status!=='connected_test'&&<p className="eco-hint">Connect on the test transport first to run a test action.</p>}
    {testResult&&<p className="eco-result" role="status">{testResult}</p>}
    <h3>Connect</h3><div className="eco-form">
     <label>Transport<select value={connectTransport} onChange={e=>setConnectTransport(e.target.value)}><option value="test-fake">Test transport</option><option value="live">Live (needs qualification)</option></select></label>
     <label>Account label<input value={connectLabel} onChange={e=>setConnectLabel(e.target.value)} placeholder="e.g. Test Slack"/></label>
     <label>Secret name (never a value)<input value={connectSecret} onChange={e=>setConnectSecret(e.target.value)} placeholder="e.g. SLACK_BOT_TOKEN"/></label>
     <div className="eco-actions"><button type="button" className="desk-primary" disabled={busy} onClick={()=>void connectIntegration(selectedInt)}><Plug size={14}/>Connect</button>
     {selectedInt.status!=='not_connected'&&<button type="button" className="desk-secondary" disabled={busy} onClick={()=>void disconnectIntegration(selectedInt)}>Disconnect</button>}</div>
    </div>
   </section>}</div>
  </section>}
  {tab==='telephony'&&<section aria-label="Telephony providers">
   <div className="eco-filters"><label className="eco-search"><Search size={14}/><input value={telQuery} onChange={e=>{setTelQuery(e.target.value);void loadTelephony(0,e.target.value,telSource)}} placeholder="Search 180 voice providers…" aria-label="Search telephony providers"/></label>
   <label>Providers<select value={telSource} onChange={e=>{setTelSource(e.target.value);void loadTelephony(0,telQuery,e.target.value)}}><option value="">All providers</option><option value="audit">Named in the audit</option><option value="marketplace">Marketplace registry</option></select></label>
   <span className="eco-hint">{telTotal} providers in the registry</span></div>
   <p className="eco-hint">Zoho Voice — cloud PBX, call recording, IVR, voicemail — opened in the audit but not installed, because installing would create a real external telephony account. The same rule applies here: installing a provider records your choice; the account itself still needs live qualification, and no provider is contacted. Phone in Priyo is call-log-only today.</p>
   <div className="eco-grid">{telephony.map(p=><article key={p.id} className="eco-card"><header><h3>{p.name}</h3></header><p>{p.summary}</p>{p.features.length>0&&<p>Features: {p.features.join(' · ')}</p>}<footer><span>{p.source==='audit'?'Named in the audit':'Marketplace registry'}</span><span>Visit site · Provider pricing</span><span>{installStatusLabel(p.install_status)}</span></footer>
    {p.install_status==='not_installed'
     ?<button type="button" className="desk-primary" disabled={busy} onClick={()=>setConfirmInstall({kind:'telephony',id:p.id,name:p.name,pricing:'Provider pricing — see provider site'})}><Plus size={14}/>Install</button>
     :<div className="eco-actions"><button type="button" className="desk-secondary" disabled={busy} onClick={()=>void setTelephonyStatus(p,p.install_status==='installed'?'disabled':'installed')}><Power size={14}/>{p.install_status==='installed'?'Disable':'Enable'}</button><a className="desk-secondary" href="#setup">Configure</a><button type="button" className="desk-secondary" disabled={busy} onClick={()=>void uninstallTelephony(p)}><Trash2 size={14}/>Remove</button></div>}
   </article>)}</div>
   <div className="eco-actions"><button type="button" className="desk-secondary" disabled={telPage===0} onClick={()=>void loadTelephony(telPage-1)}>Previous</button><span>Page {telPage+1} of {Math.max(1,Math.ceil(telTotal/50))}</span><button type="button" className="desk-secondary" disabled={(telPage+1)*50>=telTotal} onClick={()=>void loadTelephony(telPage+1)}>Next</button></div>
  </section>}
  {tab==='automation'&&<section aria-label="Automation">
   <p className="eco-hint">Triggers start an automation; actions are what it does. This is the catalogue Flow and Zapier use — 1,000+ apps connect through these triggers and actions. Recipes saved here are drafts: nothing executes until the workflow engine lands (Increment 25).</p>
   <div className="eco-columns">
    <div><h3>Triggers</h3><ul className="eco-catalogue">{triggers.map(t=><li key={t.id}><strong>{t.label}</strong><span>{t.source} · {t.status}{t.status!=='available'?` — ${t.provided_by}`:''}</span><small>{t.note}</small></li>)}</ul></div>
    <div><h3>Actions</h3><ul className="eco-catalogue">{actions.map(a=><li key={a.id}><strong>{a.label}</strong><span>{a.kind} · {a.status}{a.status!=='available'?` — ${a.provided_by}`:''}</span><small>{a.note}</small></li>)}</ul></div>
   </div>
   <section className="eco-form" aria-label="New recipe"><h3>Draft a recipe</h3>
    <label>Recipe name<input value={recipeName} onChange={e=>setRecipeName(e.target.value)} placeholder="e.g. Escalate new high-priority tickets"/></label>
    <label>When this happens<select value={recipeTrigger} onChange={e=>setRecipeTrigger(e.target.value)}>{triggers.map(t=><option key={t.id} value={t.id}>{t.label} ({t.status})</option>)}</select></label>
    <fieldset><legend>Then do</legend>{actions.map(a=><div key={a.id}><label className="eco-check"><input type="checkbox" checked={recipeActions.includes(a.id)} onChange={e=>setRecipeActions(all=>e.target.checked?[...all,a.id]:all.filter(id=>id!==a.id))}/>{a.label} <small>({a.status})</small></label>
     {recipeActions.includes(a.id)&&a.params.map(p=><label key={p.name}>{p.name}{p.required?' *':''}<input value={recipeParams[a.id]?.[p.name]||''} onChange={e=>setRecipeParams(all=>({...all,[a.id]:{...all[a.id],[p.name]:e.target.value}}))} placeholder={p.help}/></label>)}
    </div>)}</fieldset>
    <div className="eco-actions"><button type="button" className="desk-primary" disabled={busy||!recipeName.trim()||!recipeActions.length} onClick={()=>void saveRecipe()}><Plus size={14}/>Save draft recipe</button></div>
   </section>
   <h3>Saved recipes</h3>{recipes.length===0?<p className="eco-empty">No recipes yet. Drafts are stored, never executed.</p>:<ul className="eco-recipes">{recipes.map(r=><li key={r.id}><strong>{r.name}</strong><span>{r.trigger_id} → {r.actions.map(a=>a.action_id).join(', ')}</span><span>{r.status} · execution: {r.execution}</span>{r.warnings.length>0&&<small>{r.warnings.join(' ')}</small>}<div className="eco-actions"><button type="button" className="desk-secondary" disabled={busy} onClick={()=>void toggleRecipe(r)}><Power size={13}/>{r.enabled?'Disable':'Enable'}</button><button type="button" className="desk-secondary" disabled={busy} onClick={()=>void testRecipe(r)}>Dry run</button></div></li>)}</ul>}
  </section>}
  {tab==='zia'&&<section aria-label="Assistant">
   {!ziaStatus?<p role="status">Loading Zia status…</p>:<>
    <div className="eco-zia-head"><div><h2>Assistant — Priyo intelligence</h2><p>{ziaStatus.enabled?`Enabled on the ${ziaStatus.provider} provider. No live model is involved.`:'Assistant services are off. Enable them to use intelligence, anomaly detection, field predictions, Answer Bot and generative drafts.'}</p></div>
    <button type="button" className="desk-primary" disabled={busy} onClick={()=>void ziaEnable(!ziaStatus.enabled)}><Bot size={14}/>{ziaStatus.enabled?'Disable Assistant':'Enable Assistant'}</button></div>
    <ul className="eco-catalogue">{ziaStatus.capabilities.map(c=><li key={c.id}><strong>{c.label}</strong><span>{ziaCapabilityState(c.status)}{c.provider?` · ${c.provider}`:''}</span><small>{c.detail}{c.note?` ${c.note}`:''}</small></li>)}</ul>
    <h3>What a live model still needs</h3><ul>{ziaStatus.live_qualification_needs.map((item,idx)=><li key={idx}>{item}</li>)}</ul>
    {ziaStatus.enabled&&<>
     <section className="eco-form" aria-label="Auto-tags and sentiment"><h3>Intelligence — tags &amp; sentiment</h3>
      <label>Ticket title<input value={ziaTitle} onChange={e=>setZiaTitle(e.target.value)} placeholder="Ticket subject"/></label>
      <label>Ticket text<textarea value={ziaBody} onChange={e=>setZiaBody(e.target.value)} rows={3} placeholder="Latest customer message…"/></label>
      <div className="eco-actions"><button type="button" className="desk-secondary" disabled={busy||!ziaTitle.trim()&&!ziaBody.trim()} onClick={()=>void ziaCall('/ecosystem/zia/intelligence/tags',{title:ziaTitle,body:ziaBody},data=>`Suggested tags: ${(data.tags as {tag:string}[]).map(t=>t.tag).join(', ')||'none'} — model output, needs a human to accept.`)}>Suggest tags</button>
      <button type="button" className="desk-secondary" disabled={busy||!ziaBody.trim()} onClick={()=>void ziaCall('/ecosystem/zia/intelligence/sentiment',{text:ziaBody},data=>`Sentiment: ${String(data.sentiment)} (score ${String(data.score)}) — word-list heuristic, not a model.`)}>Check sentiment</button>
      <button type="button" className="desk-secondary" disabled={busy||!ziaTitle.trim()&&!ziaBody.trim()} onClick={()=>void ziaCall('/ecosystem/zia/field-predictions',{title:ziaTitle,body:ziaBody},data=>`Suggested priority: ${String(data.priority)}; classification: ${String(data.classification)} — model output, needs a human to accept.`)}>Predict fields</button></div>
      <label>Daily ticket counts (one label:count per line)<textarea value={ziaSeries} onChange={e=>setZiaSeries(e.target.value)} rows={5}/></label>
      <div className="eco-actions"><button type="button" className="desk-secondary" disabled={busy} onClick={()=>{
       const series=parseAnomalySeries(ziaSeries)
       if(!series.length){setError('Give at least one "label:count" line.');return}
       void ziaCall('/ecosystem/zia/anomaly/scan',{series},data=>`Anomalies: ${((data.anomalies as {label:string;count:number;z:number;direction:string}[])||[]).map(a=>`${a.label} (${a.count}, z=${a.z}, ${a.direction})`).join('; ')||'none'} — mean ${String(data.mean)}, ${String(data.points)} points.`)
      }}>Scan for anomalies</button></div>
     </section>
     <section className="eco-form" aria-label="Answer Bot and generative drafts"><h3>Answer Bot &amp; generative drafts</h3>
      <p className="eco-hint">Drafts come only from authorised sources you supply — paste an approved article excerpt below, or ask without sources and the draft will say so plainly. Every draft is labelled model output and needs a human to accept it; nothing is ever sent automatically.</p>
      <label>Question<input value={ziaQuestion} onChange={e=>setZiaQuestion(e.target.value)} placeholder="What the customer asked…"/></label>
      <label>Source title (optional)<input value={ziaSourceTitle} onChange={e=>setZiaSourceTitle(e.target.value)} placeholder="Approved article title"/></label>
      <label>Source excerpt (optional)<textarea value={ziaSourceExcerpt} onChange={e=>setZiaSourceExcerpt(e.target.value)} rows={3} placeholder="Paste the approved excerpt the answer must come from…"/></label>
      <div className="eco-actions"><button type="button" className="desk-secondary" disabled={busy||!ziaQuestion.trim()} onClick={()=>ziaAsk('/ecosystem/zia/answer-bot/ask')}>Ask Answer Bot</button>
      <button type="button" className="desk-secondary" disabled={busy||!ziaQuestion.trim()} onClick={()=>ziaAsk('/ecosystem/zia/generative/draft')}>Draft a reply</button></div>
     </section>
     {ziaResult&&<p className="eco-result" role="status">{ziaResult}</p>}
    </>}
   </>}
  </section>}
 </div>
}
