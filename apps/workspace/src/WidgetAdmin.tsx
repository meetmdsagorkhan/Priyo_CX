import {useEffect,useState} from 'react'
import {LoadingState} from './States'
import {AlertTriangle,CheckCircle2,Code2,Save} from 'lucide-react'
import {api} from './types'
import {resolveWidgetTheme,widgetLauncherCheck,widgetModeAvailability,widgetPublishProblems} from './widgetTypes'
import type {PublicWidget,WidgetSettings} from './widgetTypes'
import {SupportWidgetPanel} from './SupportWidget'
import './widget.css'

type ReadinessItem={key:string;label:string;ok:boolean;detail:string}
type Detection={origin:string;last_seen:string;state:string;count:number}
type Config={version:number;settings:WidgetSettings;public?:PublicWidget;
 readiness?:{items:ReadinessItem[];warnings:string[];can_publish:boolean};detections?:Detection[]}
type TextField='title'|'greeting'|'launcher'|'chat_label'|'ticket_label'|'knowledge_label'|'knowledge_locale'
const labels:[TextField,string,number][]=[
 ['title','Panel title',60],['greeting','Welcome message',180],['launcher','Launcher label',30],
 ['chat_label','Chat label',32],['ticket_label','Ticket label',32],['knowledge_label','Knowledge label',32],
]
const colors:[('accent'|'background'|'text'),string][]=[['accent','Accent'],['background','Panel background'],['text','Panel text']]

export default function WidgetAdmin({localCore=false}:{localCore?:boolean}){
 const [settings,setSettings]=useState<WidgetSettings|null>(null),[version,setVersion]=useState(0),[origins,setOrigins]=useState('')
 const [publicConfig,setPublicConfig]=useState<PublicWidget|null>(null)
 const [readiness,setReadiness]=useState<Config['readiness']>(undefined),[detections,setDetections]=useState<Detection[]>([])
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const [previewChoice,setPreviewChoice]=useState<'visitor'|'light'|'dark'>('visitor')
 const [testResult,setTestResult]=useState('')
 /* Snippet diagnostics (D66/D67): if the script itself is blocked
    (bot challenge, CSP script-src, network) the onerror says so in the
    host page console instead of failing silently. No secret in snippet. */
 const snippet='<script src="'+location.origin+'/priyo/workspace/widget.js" defer '+
  'onerror="console.error(\'[Priyo widget] loader script blocked or unreachable: check this page allows script-src '+location.origin+' and that the widget host is not behind a bot challenge for script requests.\')"></script>'
 function apply(value:Config){
  setSettings(value.settings);setVersion(value.version);setOrigins(value.settings.origins.join('\n'))
  setPublicConfig(value.public??null);setReadiness(value.readiness);setDetections(value.detections??[])
 }
 async function load(){
  setBusy(true);setError('');setNotice('')
  try{apply(await api<Config>('/widget/settings'))}
  catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 useEffect(()=>{void load()},[])
 function change<K extends keyof WidgetSettings>(key:K,value:WidgetSettings[K]){
  setSettings(previous=>previous?{...previous,[key]:value}:null)
  setNotice('')
 }
 const originList=origins.split(/\s+/).filter(Boolean)
 const publishProblems=settings?widgetPublishProblems(settings,originList,publicConfig):[]
 async function save(){
  if(!settings||busy)return
  /* Publish gate (D62): never publish a widget visitors cannot use. */
  if(publishProblems.length>0){setError(publishProblems.join(' '));return}
  /* Launcher visibility: refuse a launcher colour that fails 4.5:1
     against the panel background, with the reason shown. */
  const check=widgetLauncherCheck(settings)
  if(!check.ok){setError(check.reason);return}
  setBusy(true);setError('');setNotice('')
  try{
   const value=await api<Config>('/widget/settings','PUT',{version,settings:{...settings,origins:originList}})
   apply(value);setNotice('Widget settings saved.'+(value.readiness?.warnings.length?' '+value.readiness.warnings.join(' '):''))
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function testInstallation(){
  setTestResult('Checking…')
  const lines:string[]=[]
  try{
   const scriptResponse=await fetch('/priyo/workspace/widget.js',{credentials:'same-origin'})
   lines.push('Loader script: HTTP '+scriptResponse.status+(scriptResponse.ok?' (reachable from here)':' — blocked or missing; if a bot challenge answers script requests, exempt the widget paths.'))
  }catch{lines.push('Loader script: could not be fetched from here.')}
  try{
   const config=await api<PublicWidget>('/widget/config')
   lines.push(config.enabled?'Public config: published, visitors receive it.':'Public config: not published — visitors see nothing until you publish.')
  }catch(e){lines.push('Public config: failed — '+(e as Error).message)}
  const seen=detections.filter(row=>originList.includes(row.origin))
  lines.push(seen.length?('Detected on: '+seen.map(row=>row.origin+' (last seen '+row.last_seen+', state '+row.state+')').join('; '))
   :'Not detected on any allowed origin yet. Install the script there and open the page; detection is recorded automatically.')
  const stray=detections.filter(row=>!originList.includes(row.origin))
  if(stray.length)lines.push('Seen on origins that are NOT allowed (widget blocked there): '+stray.map(row=>row.origin).join(', ')+'. Add the exact origin above if that site should have the widget.')
  setTestResult(lines.join('\n'))
 }
 /* Preview = production (D60): the real panel component, the
    server-resolved config (chat topic / published knowledge), and the
    same visitor-theme logic — with an explicit light/dark toggle so
    both visitor themes can be checked. Configured colours are
    respected in both themes (dark derives from them). */
 const visitorTheme=settings?resolveWidgetTheme(settings.theme,typeof window!=='undefined'&&typeof window.matchMedia==='function'&&window.matchMedia('(prefers-color-scheme: dark)').matches):'light'
 const previewTheme=previewChoice==='visitor'?visitorTheme:previewChoice
 const previewSettings:PublicWidget|null=settings?{...settings,
  chat_topic:localCore&&publicConfig?publicConfig.chat_topic:settings.chat_topic,
  knowledge_published:publicConfig?.knowledge_published,guest_attachments:publicConfig?.guest_attachments,
  preview:true}:null
 const modeRows=previewSettings?widgetModeAvailability(previewSettings):[]
 return <section className="widget-config">
  <header><h1>Support widget</h1><p>Manage the support panel installed on Priyo websites and the dashboard.</p></header>
  {error&&<div className="desk-error" role="alert">{error}<button type="button" disabled={busy} onClick={()=>void load()}>Reload saved settings</button></div>}
  {notice&&<p role="status">{notice}</p>}
  {!settings?busy&&<LoadingState label="Loading widget settings…"/>:<div className="widget-config-grid">
   <form onSubmit={e=>{e.preventDefault();void save()}}>
    <label className="widget-config-check"><input type="checkbox" checked={settings.enabled} onChange={e=>change('enabled',e.target.checked)}/>Publish support widget</label>
    {settings.enabled&&publishProblems.length>0&&<div className="desk-error" role="alert">{publishProblems.join(' ')} Saving is blocked until this is fixed.</div>}
    <label>Allowed website origins<textarea value={origins} onChange={e=>setOrigins(e.target.value)} rows={3} placeholder="https://www.priyo.com" aria-describedby="widget-origins-hint"/></label>
    <small id="widget-origins-hint">Enter each website’s exact HTTPS origin, one per line — scheme and host must match the page the script is installed on (https://www.priyo.com and https://priyo.com are different origins; paths are not allowed). A site that is not listed gets a console diagnostic naming its origin, and appears under “detected” below as not allowed.</small>
    {labels.map(([key,label,maxLength])=><label key={key}>{label}<input required maxLength={maxLength} value={settings[key]} onChange={e=>change(key,e.target.value)}/></label>)}
    <div className="widget-config-pair">{colors.map(([key,label])=><label key={key}>{label}<input type="color" value={settings[key]} onChange={e=>change(key,e.target.value)}/></label>)}</div>
    <label>Widget theme<select value={settings.theme??'system'} onChange={e=>change('theme',e.target.value as WidgetSettings['theme'])}><option value="system">Follow visitor's system</option><option value="light">Light</option><option value="dark">Dark</option></select></label>
    <small>How the widget looks to visitors. It never follows the agent workspace theme. Dark mode derives from your colours above (darkened background, lightened text and accent) instead of replacing them, so check both with the preview toggle. The launcher must stay visible against the panel background (contrast 4.5:1); a pair that fails is refused when you save.</small>
    <div className="widget-config-pair">
     <label>Font family<select value={settings.font} onChange={e=>change('font',e.target.value as WidgetSettings['font'])}><option value="manrope">Manrope</option><option value="system">System sans-serif</option><option value="serif">Georgia</option><option value="mono">Monospace</option></select></label>
     <label>Text size<input required type="number" min={12} max={20} value={settings.font_size} onChange={e=>change('font_size',e.target.valueAsNumber)}/></label>
     <label>Corner radius<input required type="number" min={0} max={28} value={settings.radius} onChange={e=>change('radius',e.target.valueAsNumber)}/></label>
     <label>Launcher position<select value={settings.position} onChange={e=>change('position',e.target.value as WidgetSettings['position'])}><option value="left">Bottom left</option><option value="right">Bottom right</option></select></label>
    </div>
    {localCore?<p className="composer-channel-note">Live chat in this widget is switched on in <a href="#setup/channels">Setup › Channels › Website chat</a>. {modeRows.find(row=>row.mode==='chat')?.available?'It is on: the Live chat tab is shown, with the offline message outside chat hours.':'It is off: the Live chat tab is hidden from visitors.'}</p>
    :<label>Live chat topic ID<input type="number" min={1} value={settings.chat_topic??''} onChange={e=>change('chat_topic',e.target.valueAsNumber||null)}/></label>}
    <label className="widget-config-check"><input type="checkbox" checked={settings.tickets} onChange={e=>change('tickets',e.target.checked)}/>Allow visitors to create tickets (guest form, no sign-in needed)</label>
    <small>Guests submit name, email, subject and message from allowed origins only (rate-limited and spam-guarded); the ticket is tagged source “widget” and agent public replies appear back in the widget. Signed-in customers can also use their account when the session cookie reaches the panel — on another website it cannot (SameSite=Lax), so the guest form is the primary route there.</small>
    <div className="widget-config-pair">
     <label>Public knowledge base ID<input type="number" min={1} value={settings.knowledge_base??''} onChange={e=>change('knowledge_base',e.target.valueAsNumber||null)}/></label>
     <label>Widget &amp; knowledge language<select value={settings.knowledge_locale.toLowerCase().startsWith('bn')?'bn':'en-us'} onChange={e=>change('knowledge_locale',e.target.value)}><option value="en-us">English</option><option value="bn">বাংলা (Bangla)</option></select></label>
    </div>
    <small>{modeRows.find(row=>row.mode==='knowledge')?.reason||'Help articles tab is shown to visitors.'}</small>
    <button className="desk-primary" disabled={busy||publishProblems.length>0}
     title={publishProblems.length>0?publishProblems.join(' '):undefined}><Save size={16}/>{busy?'Saving…':'Save widget'}</button>
    {publishProblems.length>0&&<small>Save is disabled: {publishProblems.join(' ')}</small>}
   </form>
   <aside>
    <div className="widget-preview-toggle" role="group" aria-label="Preview visitor theme">
     <span>Preview visitor theme:</span>
     {(['visitor','light','dark'] as const).map(choice=><button key={choice} type="button" className="desk-secondary"
      aria-pressed={previewChoice===choice} onClick={()=>setPreviewChoice(choice)}>
      {choice==='visitor'?'Visitor system ('+visitorTheme+')':choice==='light'?'Light':'Dark'}</button>)}
    </div>
    <div className="widget-config-preview">
     {previewSettings&&<SupportWidgetPanel key={previewTheme+String(settings.enabled)+settings.knowledge_locale} settings={previewSettings} theme={previewTheme} preview/>}
    </div>
    <div className="widget-readiness">
     <h2>Publish readiness</h2>
     <ul>{(readiness?.items??[]).map(item=><li key={item.key}>
      {item.ok?<CheckCircle2 size={17} className="widget-ready-ok" aria-label="Ready"/>:<AlertTriangle size={17} className="widget-ready-warn" aria-label="Needs attention"/>}
      <div><strong>{item.label}</strong><span>{item.detail}</span></div></li>)}
     </ul>
     {detections.length>0&&<div className="widget-detections"><h3>Widget detected (last seen)</h3>
      <ul>{detections.map(row=><li key={row.origin}>{row.origin} — {row.last_seen} · state {row.state} · {row.count} ping{row.count===1?'':'s'}
       {originList.includes(row.origin)?' · allowed':' · NOT on the allowed list — add this exact origin above to enable it there'}</li>)}</ul></div>}
     <button type="button" className="desk-secondary" onClick={()=>void testInstallation()}>Test installation</button>
     {testResult&&<pre role="status" style={{whiteSpace:'pre-wrap'}}>{testResult}</pre>}
    </div>
    <h2>Install script</h2>
    <label>Copy to the dashboard or website<textarea rows={4} readOnly value={snippet}/></label>
    <small>Install on a page whose exact origin is allowed above. If the widget does not appear, the host page console now names the reason (blocked script, unlisted origin, unpublished, or no visitor actions), and the site appears under “Widget detected”.</small>
    <button className="desk-secondary" onClick={()=>void navigator.clipboard.writeText(snippet).then(()=>setNotice('Install script copied.')).catch(()=>setError('Copy the install script from the text field.'))}><Code2 size={16}/>Copy script</button>
   </aside>
  </div>}
 </section>
}
