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
export type PublicWidget=Omit<WidgetSettings,'origins'>&{preview?:boolean}
const fonts={manrope:'Manrope Variable, system-ui, sans-serif',system:'system-ui, sans-serif',serif:'Georgia, serif',mono:'ui-monospace, monospace'}
/* Dark token values the widget maps to (DARK-SPEC.md §5 S14). The
   widget's --widget-* variables are inline styles set by widgetStyle,
   so a stylesheet rule cannot override them — the mapping lives here. */
export const WIDGET_DARK_THEME={accent:'#5cc394',background:'#132a1e',text:'#c8dccd',onAccent:'#062015'} as const
/** Resolve a widget theme setting against the visitor's OS. A stored
 *  value from before the theme setting existed reads as 'system'. */
export function resolveWidgetTheme(theme: unknown, prefersDark: boolean): 'light' | 'dark' {
 if (theme === 'dark') return 'dark'
 if (theme === 'light') return 'light'
 return prefersDark ? 'dark' : 'light'
}
export function widgetStyle(settings:PublicWidget, theme: 'light' | 'dark' = 'light'):CSSProperties {
 if (theme === 'dark') {
  return {
   '--widget-accent': WIDGET_DARK_THEME.accent, '--widget-background': WIDGET_DARK_THEME.background,
   '--widget-text': WIDGET_DARK_THEME.text, '--widget-on-accent': WIDGET_DARK_THEME.onAccent,
   '--widget-radius': settings.radius + 'px', fontFamily: fonts[settings.font], fontSize: settings.font_size,
  } as CSSProperties
 }
 const rgb=settings.accent.slice(1).match(/.{2}/g)?.map(value=>parseInt(value,16)/255)??[0,0,0]
 const luminance=rgb.map(c=>c<=0.04045?c/12.92:((c+0.055)/1.055)**2.4)
 const light=0.2126*luminance[0]+0.7152*luminance[1]+0.0722*luminance[2]
 return {
  '--widget-accent':settings.accent,'--widget-background':settings.background,'--widget-text':settings.text,
  '--widget-on-accent':light>0.179?'#000000':'#ffffff',
  '--widget-radius':settings.radius+'px',fontFamily:fonts[settings.font],fontSize:settings.font_size,
 } as CSSProperties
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
