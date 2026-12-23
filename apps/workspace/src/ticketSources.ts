// Native ticket creation channel, distinct from the latest conversation article.
export const ticketSources=[
 {key:'email',label:'Email',type:'email'},
 {key:'whatsapp',label:'WhatsApp',type:'whatsapp message'},
 {key:'facebook',label:'Facebook',type:'facebook feed comment'},
 {key:'messenger',label:'Messenger',type:'facebook direct-message'},
 {key:'instagram',label:'Instagram',type:'instagram direct-message'},
 {key:'telegram',label:'Telegram',type:'telegram personal-message'},
 {key:'line',label:'LINE',type:'line message'},
 {key:'wechat',label:'WeChat',type:'wechat message'},
 {key:'wecom',label:'WeCom',type:'wecom message'},
 {key:'discord',label:'Discord',type:'discord message'},
 {key:'sms',label:'SMS',type:'sms'},
 {key:'phone',label:'Phone',type:'phone'},
 {key:'web',label:'Web forms',type:'web'},
 {key:'chat',label:'Live chat',type:'chat'},
 {key:'x',label:'X',type:'twitter status'},
 {key:'api',label:'API channel',type:'api message'},
] as const
export type TicketSource=typeof ticketSources[number]['key']
export function ticketSource(value:string|null):TicketSource|undefined{return ticketSources.find(s=>s.key===value)?.key}
export const sourceLabel=(value:TicketSource)=>ticketSources.find(s=>s.key===value)!.label
// Increment 10: the separate #tickets/chat route was removed. Live chat is a
// channel filter of the unified TicketDesk, so a bookmarked legacy hash
// redirects to the unified inbox with the Live chat filter on.
export function legacyChatRedirect(hash:string):string|null{return hash.split('?')[0]==='#tickets/chat'?'#tickets?view=all&source=chat':null}
// Increment 23: Instagram, LINE, WeChat, WeCom and Discord join the channel
// filter. TicketDesk renders them from this list (via InboxNavigation),
// and the IM hub panel covers their pre-ticket conversations. Push-time
// wiring: inbox.py must also accept the new keys — extend the `source`
// Literal on GET /desk/tickets and TICKET_SOURCES with the native article
// types ('instagram direct-message', 'line message', 'wechat message',
// 'wecom message', 'discord message') once they are confirmed against the
// Zammad instance. Until then a new channel filter loads an empty queue;
// it never errors.
