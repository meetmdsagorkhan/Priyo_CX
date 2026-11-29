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
export function widgetStyle(settings:PublicWidget):CSSProperties {
 const rgb=settings.accent.slice(1).match(/.{2}/g)?.map(value=>parseInt(value,16)/255)??[0,0,0]
 const luminance=rgb.map(c=>c<=0.04045?c/12.92:((c+0.055)/1.055)**2.4)
 const light=0.2126*luminance[0]+0.7152*luminance[1]+0.0722*luminance[2]
 return {
  '--widget-accent':settings.accent,'--widget-background':settings.background,'--widget-text':settings.text,
  '--widget-on-accent':light>0.179?'#000000':'#ffffff',
  '--widget-radius':settings.radius+'px',fontFamily:fonts[settings.font],fontSize:settings.font_size,
 } as CSSProperties
}
