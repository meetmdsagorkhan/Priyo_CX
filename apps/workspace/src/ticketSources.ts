// Native ticket creation channel, distinct from the latest conversation article.
export const ticketSources=[
 {key:'email',label:'Email',type:'email'},
 {key:'whatsapp',label:'WhatsApp',type:'whatsapp message'},
 {key:'facebook',label:'Facebook',type:'facebook feed comment'},
 {key:'messenger',label:'Messenger',type:'facebook direct-message'},
 {key:'instagram',label:'Instagram',type:'instagram direct-message'},
 {key:'telegram',label:'Telegram',type:'telegram personal-message'},
 {key:'line',label:'LINE',type:'line message',available:false},
 {key:'wechat',label:'WeChat',type:'wechat message',available:false},
 {key:'wecom',label:'WeCom',type:'wecom message',available:false},
 {key:'discord',label:'Discord',type:'discord message',available:false},
 {key:'sms',label:'SMS',type:'sms'},
 {key:'phone',label:'Phone',type:'phone'},
 {key:'web',label:'Web forms',type:'web'},
 {key:'widget',label:'Widget',type:'widget'},
 {key:'chat',label:'Live chat',type:'chat'},
 {key:'x',label:'X',type:'twitter status'},
 {key:'api',label:'API channel',type:'api message'},
] as const
export type TicketSource=typeof ticketSources[number]['key']
export function ticketSource(value:string|null):TicketSource|undefined{const found=ticketSources.find(s=>s.key===value);return found&&!('available' in found&&found.available===false)?found.key:undefined}
export const sourceAvailable=(value:TicketSource)=>{const found=ticketSources.find(s=>s.key===value);return !(found&&'available' in found&&found.available===false)}
export const sourceLabel=(value:TicketSource)=>ticketSources.find(s=>s.key===value)!.label
// Increment 10: the separate #tickets/chat route was removed. Live chat is a
// channel filter of the unified TicketDesk, so a bookmarked legacy hash
// redirects to the unified inbox with the Live chat filter on.
export function legacyChatRedirect(hash:string):string|null{return hash.split('?')[0]==='#tickets/chat'?'#tickets?view=all&source=chat':null}
// LINE, WeChat, WeCom and Discord have no article type or adapter yet:
// they are shown as "Not available yet" and never set a filter (D49),
// so the UI channel list and the backend accepted set stay identical.
