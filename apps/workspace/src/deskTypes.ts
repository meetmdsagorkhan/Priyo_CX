export type Ticket={id:number;number:string;title:string;group_id:number;owner_id:number;customer_id:number;state_id:number;priority_id:number;state:string;state_type?:string;priority:string;group:string;owner:string;customer:string;updated_at:string;created_at:string;escalation_at:string|null}
export type Customer={id:number;name:string;email:string;phone:string;organization_id:number|null;created_at?:string}
export type EmailDelivery={status:'transport_accepted'|'attempt_failed'|'unconfirmed';attempts:number|null;updated_at:string|null}
export type Message={id:number;created_at:string;from:string;to:string;body:string;type:string;sender:string;internal:boolean;delivery:EmailDelivery|null;attachments:{id:number;filename:string;size:number}[]}
export type Conversation={ticket:Ticket;customer:Customer;messages:Message[];channel:string;can_write:boolean;can_reply_email:boolean;can_reply_web:boolean;email_from:string|null;attachment_uploads:boolean}
export type Option={id:number;name:string}
const channels=new Map([
 ['email','Email'],['sms','SMS'],['chat','Live chat'],['phone','Phone'],['web','Web form'],['fax','Fax'],
 ['facebook feed post','Facebook post'],['facebook feed comment','Facebook comment'],['facebook direct-message','Messenger'],
 ['telegram personal-message','Telegram'],['whatsapp message','WhatsApp'],
 ['twitter status','X post'],['twitter direct-message','X direct message'],
])
export const channelName=(channel:string)=>channels.get(channel)??(channel==='whatsapp'?'WhatsApp':channel==='telegram'?'Telegram':'Ticket')
export const initials=(name:string)=>name.split(' ').filter(Boolean).map(s=>s[0]).slice(0,2).join('').toUpperCase()
