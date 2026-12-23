// Ticket list helpers: table columns the agent can choose (kept per browser), the priority tone shown on cards,
// and how long the customer has been waiting for us.
export type TicketColumnKey='customer'|'status'|'owner'|'priority'|'channel'|'due'|'waiting'|'created'|'updated'|'tags'|'group'

export const TICKET_COLUMNS:{key:TicketColumnKey;label:string;sort?:'created'|'updated'|'due_date'|'waiting'}[]=[
 {key:'customer',label:'Customer'},
 {key:'status',label:'Status'},
 {key:'owner',label:'Owner'},
 {key:'priority',label:'Priority'},
 {key:'channel',label:'Channel'},
 {key:'due',label:'Due',sort:'due_date'},
 {key:'waiting',label:'Waiting',sort:'waiting'},
 {key:'created',label:'Created',sort:'created'},
 {key:'updated',label:'Updated',sort:'updated'},
 {key:'tags',label:'Tags'},
 {key:'group',label:'Department'},
]
export const DEFAULT_TICKET_COLUMNS:TicketColumnKey[]=['customer','status','owner','priority','channel','due','waiting','updated']
const STORAGE_KEY='priyo.ticketTable.columns'

export function loadTicketColumns(storage:Pick<Storage,'getItem'>|null=typeof localStorage==='undefined'?null:localStorage):TicketColumnKey[]{
 try{
  const saved=JSON.parse(storage?.getItem(STORAGE_KEY)||'null')
  if(Array.isArray(saved)){
   const known=new Set(TICKET_COLUMNS.map(c=>c.key))
   const keys=saved.filter((k:unknown):k is TicketColumnKey=>typeof k==='string'&&known.has(k as TicketColumnKey))
   if(keys.length)return [...new Set(keys)]
  }
 }catch{/* a damaged setting falls back to the default columns */}
 return [...DEFAULT_TICKET_COLUMNS]
}
export function saveTicketColumns(keys:TicketColumnKey[],storage:Pick<Storage,'setItem'>|null=typeof localStorage==='undefined'?null:localStorage){
 try{storage?.setItem(STORAGE_KEY,JSON.stringify(keys))}catch{/* private browsing: the choice lasts this visit only */}
}
// Toggle a column on or off, keeping the order of TICKET_COLUMNS for new ones; at least one column stays.
export function toggleTicketColumn(keys:TicketColumnKey[],key:TicketColumnKey):TicketColumnKey[]{
 if(keys.includes(key))return keys.length>1?keys.filter(k=>k!==key):keys
 const order=TICKET_COLUMNS.map(c=>c.key)
 return [...keys,key].sort((a,b)=>order.indexOf(a)-order.indexOf(b))
}
export function moveTicketColumn(keys:TicketColumnKey[],key:TicketColumnKey,direction:-1|1):TicketColumnKey[]{
 const i=keys.indexOf(key),j=i+direction
 if(i<0||j<0||j>=keys.length)return keys
 const next=[...keys];[next[i],next[j]]=[next[j],next[i]];return next
}

// '3 high' -> tone for the card label; normal priority shows nothing on cards.
export function priorityTone(name:string|null|undefined):'low'|'normal'|'high'|'urgent'{
 const word=(name||'').toLowerCase().replace(/^\d+\s*/,'')
 return word==='urgent'?'urgent':word==='high'?'high':word==='low'?'low':'normal'
}

// Milliseconds the customer has waited since their last message, when it is newer than our last reply and the
// ticket is still open; null when nobody is waiting on us.
export function customerWaitingMs(t:{state?:string|null;last_contact_customer_at?:string|null;last_contact_agent_at?:string|null},now:number):number|null{
 const state=(t.state||'').toLowerCase()
 if(!t.last_contact_customer_at||state==='closed'||state==='merged'||state.startsWith('pending'))return null
 const customer=Date.parse(t.last_contact_customer_at)
 if(!Number.isFinite(customer))return null
 const agent=t.last_contact_agent_at?Date.parse(t.last_contact_agent_at):NaN
 if(Number.isFinite(agent)&&agent>=customer)return null
 return Math.max(0,now-customer)
}
