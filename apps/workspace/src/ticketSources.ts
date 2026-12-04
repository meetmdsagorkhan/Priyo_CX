// Native ticket creation channel, distinct from the latest conversation article.
export const ticketSources=[
 {key:'email',label:'Email',type:'email'},
 {key:'whatsapp',label:'WhatsApp',type:'whatsapp message'},
 {key:'facebook',label:'Facebook',type:'facebook feed comment'},
 {key:'messenger',label:'Messenger',type:'facebook direct-message'},
 {key:'telegram',label:'Telegram',type:'telegram personal-message'},
 {key:'sms',label:'SMS',type:'sms'},
 {key:'phone',label:'Phone',type:'phone'},
 {key:'web',label:'Web forms',type:'web'},
 {key:'chat',label:'Live chat',type:'chat'},
 {key:'x',label:'X',type:'twitter status'},
] as const
export type TicketSource=typeof ticketSources[number]['key']
export function ticketSource(value:string|null):TicketSource|undefined{return ticketSources.find(s=>s.key===value)?.key}
export const sourceLabel=(value:TicketSource)=>ticketSources.find(s=>s.key===value)!.label
// Increment 10: the separate #tickets/chat route was removed. Live chat is a
// channel filter of the unified TicketDesk, so a bookmarked legacy hash
// redirects to the unified inbox with the Live chat filter on.
export function legacyChatRedirect(hash:string):string|null{return hash.split('?')[0]==='#tickets/chat'?'#tickets?view=all&source=chat':null}
