import type {CSSProperties} from 'react'

export type WidgetSettings={
 enabled:boolean
 origins:string[]
 title:string
 greeting:string
 launcher:string
 chat_label:string
 ticket_label:string
 knowledge_label:string
 accent:string
 background:string
 text:string
 /* Dark-mode round (DARK-SPEC.md §3.7): the visitor widget's own
    theme — Light / Dark / Follow visitor's system (the default).
    Never the agent's workspace theme. */
 theme:'light'|'dark'|'system'
 font:'manrope'|'system'|'serif'|'mono'
 font_size:number
 radius:number
 position:'left'|'right'
 chat_topic:number|null
 tickets:boolean
 knowledge_base:number|null
 knowledge_locale:string
}
export type PublicWidget=Omit<WidgetSettings,'origins'>&{preview?:boolean
 /* Server-resolved availability (bridge resolved_public): false means a
    knowledge base is set but has no published articles, so the tab is
    hidden in preview and production alike; null/undefined = unknown. */
 knowledge_published?:boolean|null
 guest_attachments?:boolean}
const fonts={manrope:'Manrope Variable, system-ui, sans-serif',system:'system-ui, sans-serif',serif:'Georgia, serif',mono:'ui-monospace, monospace'}
/* Dark theme derivation (audit D60/D31): dark mode DERIVES from the
   configured colours instead of discarding them for a hardcoded
   palette. The configured background is darkened toward black (kept
   as-is when already dark), the configured text is lightened toward
   white (kept when already light), and the configured accent is
   lightened only as far as needed to stay visible (4.5:1) on the
   derived background. A brand colour therefore survives in both
   themes, and the admin preview matches what a dark-mode visitor
   sees. WIDGET_DARK_THEME remains only as the derivation target for
   the default palette's on-accent glyph reference in tests. */
export const WIDGET_DARK_THEME={accent:'#5cc394',background:'#132a1e',text:'#c8dccd',onAccent:'#062015'} as const
/** Resolve a widget theme setting against the visitor's OS. A stored
 *  value from before the theme setting existed reads as 'system'. */
export function resolveWidgetTheme(theme: unknown, prefersDark: boolean): 'light' | 'dark' {
 if (theme === 'dark') return 'dark'
 if (theme === 'light') return 'light'
 return prefersDark ? 'dark' : 'light'
}
function hexRgb(hex:string):[number,number,number]{
 const rgb=hex.slice(1).match(/.{2}/g)?.map(value=>parseInt(value,16))??[0,0,0]
 return [rgb[0]??0,rgb[1]??0,rgb[2]??0]
}
function rgbHex(rgb:[number,number,number]):string{
 return '#'+rgb.map(value=>Math.max(0,Math.min(255,Math.round(value))).toString(16).padStart(2,'0')).join('')
}
function mix(hex:string,target:string,amount:number):string{
 const from=hexRgb(hex),to=hexRgb(target)
 return rgbHex([0,1,2].map(i=>from[i]+(to[i]-from[i])*amount) as [number,number,number])
}
function luminanceOf(hex:string):number{
 const rgb=hexRgb(hex).map(value=>value/255)
 const linear=rgb.map(c=>c<=0.04045?c/12.92:((c+0.055)/1.055)**2.4)
 return 0.2126*linear[0]+0.7152*linear[1]+0.0722*linear[2]
}
export function deriveWidgetDark(settings:Pick<PublicWidget,'accent'|'background'|'text'>):{accent:string;background:string;text:string;onAccent:string}{
 // Background: darken the configured colour until it is a dark surface.
 let background=settings.background
 for(let step=0;step<20&&luminanceOf(background)>0.02;step++)background=mix(background,'#000000',0.22)
 // Text: lighten the configured colour until it reads on that surface.
 let text=settings.text
 for(let step=0;step<24&&widgetContrastRatio(text,background)<7;step++)text=mix(text,'#ffffff',0.18)
 // Accent: keep the brand hue, lighten only until visible at 4.5:1.
 let accent=settings.accent
 for(let step=0;step<24&&widgetContrastRatio(accent,background)<4.5;step++)accent=mix(accent,'#ffffff',0.14)
 const onAccent=luminanceOf(accent)>0.179?'#000000':'#ffffff'
 return {accent,background,text,onAccent}
}
export function widgetStyle(settings:PublicWidget, theme: 'light' | 'dark' = 'light'):CSSProperties {
 if (theme === 'dark') {
  const dark=deriveWidgetDark(settings)
  return {
   '--widget-accent': dark.accent, '--widget-background': dark.background,
   '--widget-text': dark.text, '--widget-on-accent': dark.onAccent,
   '--widget-radius': settings.radius + 'px', fontFamily: fonts[settings.font], fontSize: settings.font_size,
  } as CSSProperties
 }
 const light=luminanceOf(settings.accent)
 return {
  '--widget-accent':settings.accent,'--widget-background':settings.background,'--widget-text':settings.text,
  '--widget-on-accent':light>0.179?'#000000':'#ffffff',
  '--widget-radius':settings.radius+'px',fontFamily:fonts[settings.font],fontSize:settings.font_size,
 } as CSSProperties
}
export type WidgetMode='chat'|'ticket'|'knowledge'
/** One mode-resolution rule for preview and production (D63): an action
 *  is only shown when it is actually available, with the reason named
 *  when it is not (admin checklist + preview labels use the reason). */
export function widgetModeAvailability(settings:PublicWidget):{mode:WidgetMode;label:string;available:boolean;reason:string}[]{
 return [
  {mode:'chat',label:settings.chat_label,available:!!settings.chat_topic,
   reason:settings.chat_topic?'':'Live chat is off, so this tab is hidden from visitors.'},
  {mode:'ticket',label:settings.ticket_label,available:settings.tickets,
   reason:settings.tickets?'':'Ticket creation is off, so this tab is hidden from visitors.'},
  {mode:'knowledge',label:settings.knowledge_label,
   available:!!settings.knowledge_base&&settings.knowledge_published!==false,
   reason:!settings.knowledge_base?'No knowledge base is set, so this tab is hidden from visitors.'
    :settings.knowledge_published===false?'The knowledge base has no published articles yet, so this tab is hidden until one is published.':''},
 ]
}
export function availableWidgetModes(settings:PublicWidget):WidgetMode[]{
 return widgetModeAvailability(settings).filter(row=>row.available).map(row=>row.mode)
}
/** Publish gate (D62): publishing needs at least one allowed origin and
 *  at least one available visitor action; reasons are shown, not silent. */
export function widgetPublishProblems(settings:WidgetSettings,origins:string[],publicConfig?:PublicWidget|null):string[]{
 if(!settings.enabled)return []
 const problems:string[]=[]
 if(origins.length===0)problems.push('Add at least one allowed website origin before publishing — without one the browser blocks the widget on every site.')
 const resolved:PublicWidget={...settings,chat_topic:publicConfig?publicConfig.chat_topic:settings.chat_topic,
  knowledge_published:publicConfig?.knowledge_published}
 if(availableWidgetModes(resolved).length===0)problems.push('Enable at least one visitor action before publishing (tickets, live chat, or a knowledge base with published articles) — a published widget with no actions shows visitors nothing.')
 return problems
}
/** WCAG contrast ratio between two #rrggbb colours (1–21). */
export function widgetContrastRatio(a: string, b: string): number {
 const channel=(hex: string)=>{
  const rgb=hex.slice(1).match(/.{2}/g)?.map(value=>parseInt(value,16)/255)??[0,0,0]
  const luminance=rgb.map(c=>c<=0.04045?c/12.92:((c+0.055)/1.055)**2.4)
  return 0.2126*luminance[0]+0.7152*luminance[1]+0.0722*luminance[2]
 }
 const light=Math.max(channel(a),channel(b)), dark=Math.min(channel(a),channel(b))
 return (light+0.05)/(dark+0.05)
}
/** Launcher visibility check (DARK-SPEC.md §5 S14): the launcher
 *  (accent fill) must read against the widget background at 4.5:1 or
 *  better — a dark-on-dark pair would make the button disappear. */
export function widgetLauncherCheck(settings: Pick<PublicWidget, 'accent' | 'background'>): {ok: boolean; ratio: number; reason: string} {
 const ratio=widgetContrastRatio(settings.accent, settings.background)
 if (ratio>=4.5) return {ok:true, ratio, reason:''}
 return {ok:false, ratio, reason:`The launcher colour ${settings.accent} is too close to the panel background ${settings.background} (contrast ${ratio.toFixed(2)}:1, needs 4.5:1). Choose a brighter launcher colour so the button stays visible.`}
}

/** The visitor details a website sent with postMessage (round 2.5): an identity, null to forget it, or undefined (not ours). */
export function identityFromMessage(data:unknown):{identifier:string;hash:string;name?:string;email?:string}|null|undefined{
 if(!data||typeof data!=='object'||(data as {type?:unknown}).type!=='priyo-support:identify')return undefined
 const user=(data as {user?:unknown}).user
 if(user===null)return null
 if(!user||typeof user!=='object')return undefined
 const {identifier,hash,name,email}=user as Record<string,unknown>
 if(typeof identifier!=='string'||!identifier.trim()||identifier.length>200||typeof hash!=='string'||!/^[0-9a-f]{64}$/i.test(hash))return undefined
 return {identifier:identifier.trim(),hash:hash.toLowerCase(),...(typeof name==='string'&&name.trim()?{name:name.trim().slice(0,120)}:{}),...(typeof email==='string'&&email.trim()?{email:email.trim().slice(0,200)}:{})}
}
