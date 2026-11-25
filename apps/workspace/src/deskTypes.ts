export type Ticket={id:number;number:string;title:string;group_id:number;owner_id:number;customer_id:number;state_id:number;priority_id:number;state:string;state_type?:string;priority:string;group:string;owner:string;customer:string;updated_at:string;created_at:string;escalation_at:string|null}
export type Customer={id:number;name:string;email:string;phone:string;organization_id:number|null;created_at?:string}
export type Message={id:number;created_at:string;from:string;to:string;body:string;type:string;sender:string;internal:boolean;attachments:{id:number;filename:string;size:number}[]}
export type Conversation={ticket:Ticket;customer:Customer;messages:Message[];channel:string;can_write:boolean;can_reply_email:boolean;email_from:string|null}
export type Option={id:number;name:string}
export const channelName=(channel:string)=>channel.includes('whatsapp')?'WhatsApp':channel.includes('telegram')?'Telegram':channel.includes('facebook')?'Messenger':channel.includes('email')?'Email':channel==='chat'?'Live chat':channel==='phone'?'Phone':'Ticket'
export const initials=(name:string)=>name.split(' ').filter(Boolean).map(s=>s[0]).slice(0,2).join('').toUpperCase()
