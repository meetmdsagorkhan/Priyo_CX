// Round 2.9 — outgoing webhooks: event names for people, delivery states in words, the payload the server accepts.
export type Subscription={id:string;data:{name:string;url:string;events:string[];active:boolean;include_text?:boolean;has_secret?:boolean}}
export type SubscriptionList={items:Subscription[];events:string[];sent_events:string[];local_core:boolean;switched_on:boolean;secret_key_configured:boolean}
export type Delivery={id:string;event:string;status:'queued'|'sent'|'failed'|'uncertain';attempts:number;http_status:number|null;error:string;ticket_id:number|null;created_at:string|null;last_try_at:string|null}
export type Draft={name:string;url:string;events:string[];active:boolean;include_text:boolean}

export const EVENT_LABELS:Record<string,string>={
 'ticket.created':'Ticket created','ticket.updated':'Ticket changed','ticket.closed':'Ticket closed',
 'comment.added':'Public message added (customer or agent)','ticket.resolved':'Ticket resolved (closed by staff, not the customer)','customer.created':'Customer created (any department; imported ones excluded)',
 'sla.breached':'Service level breached','article.published':'Knowledge article published','ping':'Test ping',
}
export const eventLabel=(e:string)=>EVENT_LABELS[e]||e

const ERRORS:Record<string,string>={
 connect_failed:'could not connect',no_answer_after_sending:'no answer came after sending',private_address:'the address is a private or local network address',
 not_https:'the address is not https',dns_failed:'the address could not be looked up',redirect_not_followed:'the receiver answered with a redirect, which is not followed',
 no_signing_secret:'the subscription has no signing secret',subscription_removed_or_off:'the subscription was removed or switched off',
}

/** One line for the delivery log. */
export function deliveryText(d:Pick<Delivery,'status'|'http_status'|'error'|'attempts'>):string{
 const why=d.error?(ERRORS[d.error.split(';')[0]]||d.error)+(d.error.includes('gave up')?` (gave up after ${d.attempts} tries)`:''):''
 if(d.status==='sent')return `Delivered (answer ${d.http_status})`
 if(d.status==='queued')return d.attempts?`Waiting to try again — ${why||'not delivered yet'}`:'Queued, not sent yet'
 if(d.status==='uncertain')return `Uncertain — ${why||'no answer'}. Not retried automatically; the receiver may have it.`
 return `Failed — ${why||'refused'}${d.http_status&&!why.includes(String(d.http_status))?` (answer ${d.http_status})`:''}`
}

export const emptyDraft=():Draft=>({name:'',url:'https://',events:['ticket.created'],active:true,include_text:false})

/** What problem stops saving, or ''. */
export function draftProblem(d:Draft):string{
 if(d.name.trim().length<2)return 'Give the subscription a name.'
 if(!/^https:\/\/[^\s/]+\.[^\s]+/.test(d.url.trim()))return 'The address must start with https:// and name a server.'
 if(!d.events.length)return 'Choose at least one event.'
 return ''
}

export function draftPayload(groupId:number,d:Draft){
 return {group_id:groupId,name:d.name.trim(),url:d.url.trim(),events:d.events,active:d.active,include_text:d.include_text,secret_ref:''}
}
