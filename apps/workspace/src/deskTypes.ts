export type Ticket={id:number;number:string;title:string;group_id:number;owner_id:number;customer_id:number;state_id:number;priority_id:number;state:string;state_type?:string;priority:string;group:string;owner:string;customer:string;updated_at:string;created_at:string;escalation_at:string|null;pending_time?:string|null;create_article_type?:string|null;last_contact_customer_at?:string|null;last_contact_agent_at?:string|null}
export type Customer={id:number;name:string;email:string;phone:string;organization_id:number|null;created_at?:string}
export type EmailDelivery={status:'queued'|'transport_accepted'|'delivered'|'read'|'failed'|'attempt_failed'|'unconfirmed'|'unknown';attempts:number|null;updated_at:string|null;provider_message_id?:string|null}
export type Message={id:number;created_at:string;from:string;to:string;body:string;type:string;sender:string;internal:boolean;channel:string;visibility:'public'|'private';delivery:EmailDelivery|null;merged_from?:{ticket_id:number;number?:string|null}|null;attachments:{id:number;filename:string;size:number}[]}
export type Conversation={merged_into?:{id:number;number:string|null;title:string|null}|null;ticket:Ticket;customer:Customer;messages:Message[];channel:string;channels:string[];can_write:boolean;can_reply_email:boolean;can_reply_web:boolean;can_reply_whatsapp:boolean;can_reply_channel?:boolean;channel_reply?:{kind:string;type:string;label:string;max_text:number;ready:boolean;problem:string|null;connection:string|null;window_ends:string|null}|null;email_from:string|null;attachment_uploads:boolean;attachment_scanner?:{configured:boolean;detail:string}}
export type Option={id:number;name:string;state_type?:string|null;selectable?:boolean}
// Delivery wording is a pure function so node tests can assert it without a DOM.
// 'delivered' and 'read' are only ever shown from a provider receipt —
// the bridge never asserts them from a queue or transport acknowledgement.
export const deliveryStatusLabel=(status:EmailDelivery['status'])=>status==='delivered'?'Delivered':status==='read'?'Read':status==='failed'||status==='attempt_failed'?'Send attempt failed':status==='transport_accepted'?'Sent to mail transport':status==='queued'?'Queued':'Delivery unconfirmed'
export const deliveryStatusDetail=(status:EmailDelivery['status'])=>status==='delivered'?'Provider receipt received. The recipient was reached.':status==='read'?'Provider read receipt received.':status==='failed'||status==='attempt_failed'?'Native retries may still occur. Check channel health before sending another message.':status==='transport_accepted'?'Recipient delivery and read status are unconfirmed.':status==='queued'?'Not yet accepted by the transport. No provider receipt is available.':'Refresh the conversation to check native status. No provider receipt is available. Do not send this message again until its status is confirmed — there is no resend here, use Check delivery status below.'
const channels=new Map([
 ['email','Email'],['sms','SMS'],['chat','Live chat'],['phone','Phone'],['web','Web form'],['widget','Widget'],['fax','Fax'],
 ['facebook feed post','Facebook post'],['facebook feed comment','Facebook comment'],['facebook direct-message','Messenger'],
 ['telegram personal-message','Telegram'],['whatsapp message','WhatsApp'],
 ['instagram direct-message','Instagram'],['line message','LINE'],['wechat message','WeChat'],
 ['wecom message','WeCom'],['discord message','Discord'],
 ['twitter status','X post'],['twitter direct-message','X direct message'],['api message','API channel'],
 // Unified-timeline channel keys (inbox.article_channel) alongside native types.
 ['whatsapp','WhatsApp'],['messenger','Messenger'],['telegram','Telegram'],['note','Private note'],
 ['instagram','Instagram'],['line','LINE'],['wechat','WeChat'],['wecom','WeCom'],['discord','Discord'],['api','API channel'],
])
export const channelName=(channel:string)=>channels.get(channel)??(channel==='x'?'X':'Ticket')
export const initials=(name:string)=>{const words=(name||'').split(/\s+/).map(w=>w.replace(/^[^\p{L}\p{N}]+/u,'')).filter(Boolean);const letters=words.map(w=>[...w][0]).filter(Boolean);return (letters.slice(0,2).join('')||'?').toUpperCase()}
/** D18: one platform-detected shortcut label. Mac shows ⌘, others Ctrl. */
export const isMacPlatform=()=>typeof navigator!=='undefined'&&/Mac|iPhone|iPad/.test(navigator.platform||navigator.userAgent||'')
export const shortcutLabel=(key:string)=>isMacPlatform()?`⌘${key}`:`Ctrl+${key}`
