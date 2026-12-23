import {useEffect,useState} from 'react'
import {Code2,MessageCircle,Save} from 'lucide-react'
import {api} from './types'
import {resolveWidgetTheme,widgetLauncherCheck,widgetStyle} from './widgetTypes'
import type {WidgetSettings} from './widgetTypes'
import {widgetModes} from './SupportWidget'
import './widget.css'

type Config={version:number;settings:WidgetSettings}
type TextField='title'|'greeting'|'launcher'|'chat_label'|'ticket_label'|'knowledge_label'|'knowledge_locale'
const labels:[TextField,string,number][]=[
 ['title','Panel title',60],['greeting','Welcome message',180],['launcher','Launcher label',30],
 ['chat_label','Chat label',32],['ticket_label','Ticket label',32],['knowledge_label','Knowledge label',32],
]
const colors:[('accent'|'background'|'text'),string][]=[['accent','Accent'],['background','Panel background'],['text','Panel text']]

export default function WidgetAdmin({localCore=false}:{localCore?:boolean}){
 const [settings,setSettings]=useState<WidgetSettings|null>(null),[version,setVersion]=useState(0),[origins,setOrigins]=useState('')
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const snippet='<script src="'+location.origin+'/priyo/workspace/widget.js" defer></script>'
 async function load(){
  setBusy(true);setError('');setNotice('')
  try{const value=await api<Config>('/widget/settings');setSettings(value.settings);setVersion(value.version);setOrigins(value.settings.origins.join('\n'))}
  catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 useEffect(()=>{void load()},[])
 function change<K extends keyof WidgetSettings>(key:K,value:WidgetSettings[K]){
  setSettings(previous=>previous?{...previous,[key]:value}:null)
  setNotice('')
 }
 async function save(){
  if(!settings||busy)return
  /* Launcher visibility (DARK-SPEC.md §5 S14): refuse a launcher
     colour that fails 4.5:1 against the panel background, with the
     reason shown — never save a button visitors cannot see. */
  const check=widgetLauncherCheck(settings)
  if(!check.ok){setError(check.reason);return}
  setBusy(true);setError('');setNotice('')
  try{
   const value=await api<Config>('/widget/settings','PUT',{version,settings:{...settings,origins:origins.split(/\s+/).filter(Boolean)}})
   setSettings(value.settings);setVersion(value.version);setOrigins(value.settings.origins.join('\n'));setNotice('Widget settings saved.')
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 /* Preview theme: the admin's OS stands in for the visitor's when the
    setting is 'Follow visitor's system' (DARK-SPEC.md §3.7). */
 const previewTheme=settings?resolveWidgetTheme(settings.theme,typeof window!=='undefined'&&typeof window.matchMedia==='function'&&window.matchMedia('(prefers-color-scheme: dark)').matches):'light'
 return <section className="widget-config">
  <header><h1>Support widget</h1><p>Manage the support panel installed on Priyo websites and the dashboard.</p></header>
  {error&&<div className="desk-error" role="alert">{error}<button type="button" disabled={busy} onClick={()=>void load()}>Reload saved settings</button></div>}
  {notice&&<p role="status">{notice}</p>}
  {!settings?busy&&<p role="status">Loading widget settings…</p>:<div className="widget-config-grid">
   <form onSubmit={e=>{e.preventDefault();void save()}}>
    <label className="widget-config-check"><input type="checkbox" checked={settings.enabled} onChange={e=>change('enabled',e.target.checked)}/>Publish support widget</label>
    <label>Allowed website origins<textarea value={origins} onChange={e=>setOrigins(e.target.value)} rows={3} placeholder="https://dashboard.example.com" aria-describedby="widget-origins-hint"/></label>
    <small id="widget-origins-hint">Enter each website’s exact HTTPS origin, one per line.</small>
    {labels.map(([key,label,maxLength])=><label key={key}>{label}<input required maxLength={maxLength} value={settings[key]} onChange={e=>change(key,e.target.value)}/></label>)}
    <div className="widget-config-pair">{colors.map(([key,label])=><label key={key}>{label}<input type="color" value={settings[key]} onChange={e=>change(key,e.target.value)}/></label>)}</div>
    <label>Widget theme<select value={settings.theme??'system'} onChange={e=>change('theme',e.target.value as WidgetSettings['theme'])}><option value="system">Follow visitor's system</option><option value="light">Light</option><option value="dark">Dark</option></select></label>
    <small>How the widget looks to visitors. It never follows the agent workspace theme. The launcher must stay visible against the panel background (contrast 4.5:1); a pair that fails is refused when you save.</small>
    <div className="widget-config-pair">
     <label>Font family<select value={settings.font} onChange={e=>change('font',e.target.value as WidgetSettings['font'])}><option value="manrope">Manrope</option><option value="system">System sans-serif</option><option value="serif">Georgia</option><option value="mono">Monospace</option></select></label>
     <label>Text size<input required type="number" min={12} max={20} value={settings.font_size} onChange={e=>change('font_size',e.target.valueAsNumber)}/></label>
     <label>Corner radius<input required type="number" min={0} max={28} value={settings.radius} onChange={e=>change('radius',e.target.valueAsNumber)}/></label>
     <label>Launcher position<select value={settings.position} onChange={e=>change('position',e.target.value as WidgetSettings['position'])}><option value="left">Bottom left</option><option value="right">Bottom right</option></select></label>
    </div>
    {localCore?<p className="composer-channel-note">Live chat in this widget is switched on in <a href="#setup/channels">Setup › Channels › Website chat</a>.</p>:<label>Live chat topic ID<input type="number" min={1} value={settings.chat_topic??''} onChange={e=>change('chat_topic',e.target.valueAsNumber||null)}/></label>}
    <label className="widget-config-check"><input type="checkbox" checked={settings.tickets} onChange={e=>change('tickets',e.target.checked)}/>Allow signed-in customers to create tickets</label>
    <div className="widget-config-pair">
     <label>Public knowledge base ID<input type="number" min={1} value={settings.knowledge_base??''} onChange={e=>change('knowledge_base',e.target.valueAsNumber||null)}/></label>
     <label>Knowledge language<input required value={settings.knowledge_locale} maxLength={24} onChange={e=>change('knowledge_locale',e.target.value)}/></label>
    </div>
    <button className="desk-primary" disabled={busy}><Save size={16}/>{busy?'Saving…':'Save widget'}</button>
   </form>
   <aside>
    <div className="support-widget widget-config-preview" style={widgetStyle(settings,previewTheme)}>
     <section className="widget-panel" aria-label="Widget appearance preview">
      <header><div><h1>{settings.title}</h1><p>{settings.greeting}</p></div><MessageCircle size={22}/></header>
      <nav aria-label="Enabled widget actions">{widgetModes(settings).map(({mode,label,icon:Icon})=><button disabled type="button" key={mode}><Icon size={17}/>{label}</button>)}</nav>
      <div className="widget-content"><span className="widget-launcher widget-primary widget-preview-launcher"><MessageCircle size={18}/>{settings.launcher}</span></div>
     </section>
    </div>
    <h2>Install script</h2>
    <label>Copy to the dashboard or website<textarea rows={3} readOnly value={snippet}/></label>
    <button className="desk-secondary" onClick={()=>void navigator.clipboard.writeText(snippet).then(()=>setNotice('Install script copied.')).catch(()=>setError('Copy the install script from the text field.'))}><Code2 size={16}/>Copy script</button>
   </aside>
  </div>}
 </section>
}
