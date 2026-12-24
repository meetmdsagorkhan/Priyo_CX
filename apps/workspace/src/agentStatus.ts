// Round 2.7 — the agent's status, as one word for people, and the idle time the heartbeat reports.
export type AgentStatus='available'|'busy'|'break'|'offline'
export type StatusView={status:AgentStatus;set:boolean;auto_away:boolean;note:string;last_active_at:string|null;since:string|null}

export const STATUS_CHOICES:{value:AgentStatus;label:string;hint:string}[]=[
 {value:'available',label:'Available',hint:'Ready for new chats and tickets'},
 {value:'busy',label:'Busy',hint:'Working, but no new chats'},
 {value:'break',label:'On a break',hint:'Back soon'},
 {value:'offline',label:'Offline',hint:'Not working now'},
]

/** "Away" when the helpdesk set it because nobody used Priyo for a while; otherwise the chosen status. */
export function statusLabel(v:Pick<StatusView,'status'|'auto_away'>):string{
 if(v.auto_away)return 'Away'
 return STATUS_CHOICES.find(c=>c.value===v.status)?.label||'Offline'
}

/** The CSS state for the coloured dot (the label always says it in words too). */
export function statusTone(v:Pick<StatusView,'status'|'auto_away'>):'on'|'busy'|'break'|'off'{
 if(v.auto_away)return 'off'
 return v.status==='available'?'on':v.status==='offline'?'off':v.status==='break'?'break':'busy'
}

/** Whole seconds since the agent last used the page (a hidden tab counts as not being used). */
export function idleSeconds(lastActivity:number,now:number,hiddenSince:number|null):number{
 const from=hiddenSince!==null?Math.min(lastActivity,hiddenSince):lastActivity
 return Math.max(0,Math.floor((now-from)/1000))
}

export const HEARTBEAT_MS=60000
