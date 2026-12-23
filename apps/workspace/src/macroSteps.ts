// Round 2.6 — what a macro does, in words, and the checks the server makes, so the screens agree with it.
export type Macro={id:string;group_id:number;title:string;state_id:number|null;snooze_hours:number|null;priority_id:number|null;note_body:string;
 owner:'keep'|'me'|'agent'|'unassign';owner_id:number|null;team_id:string|null;add_labels:string[];remove_labels:string[];reply_body:string;
 attributes:Record<string,unknown>;version?:number;created_at?:string}
export type MacroDraft=Omit<Macro,'id'|'version'|'created_at'>
export type Named={id:number|string;name:string}
export type Lookups={states?:Named[];priorities?:Named[];teams?:Named[];agents?:Named[];fields?:{id:string;label:string}[]}

export const PENDING=(name:string)=>name.startsWith('pending')
export const PLACEHOLDERS=['customer_name','agent_name','number','title']

export function emptyMacro(groupId:number):MacroDraft{
 return {group_id:groupId,title:'',state_id:null,snooze_hours:null,priority_id:null,note_body:'',owner:'keep',owner_id:null,team_id:null,add_labels:[],remove_labels:[],reply_body:'',attributes:{}}
}

/** "a, B ,a" -> ['a','b']: labels are lower-case and unique, like the server keeps them. */
export function parseLabels(text:string):string[]{
 return [...new Set(text.split(',').map(t=>t.trim().toLowerCase().replace(/\s+/g,' ')).filter(Boolean))]
}

// Same display rule as ticketCore (kept here so this file stands alone): "2 normal" → "Normal".
function label(name:string){const t=name.replace(/^\d+\s*/,'');return t?t[0].toUpperCase()+t.slice(1):t}
function nameOf(list:Named[]|undefined,id:number|string|null,fallback:string){return list?.find(x=>x.id===id)?.name||fallback}
function show(value:unknown){return Array.isArray(value)?value.join(', '):value===true?'Yes':value===false?'No':String(value)}

/** The macro's steps in the order they run. A customer reply is marked public. */
export function macroSteps(m:MacroDraft,l:Lookups={}):{text:string;public?:boolean}[]{
 const steps:{text:string;public?:boolean}[]=[]
 if(m.reply_body.trim())steps.push({text:`Reply to the customer: “${m.reply_body.trim().slice(0,70)}${m.reply_body.trim().length>70?'…':''}”`,public:true})
 if(m.state_id!==null){const name=label(nameOf(l.states,m.state_id,'#'+m.state_id));steps.push({text:'Status → '+name+(m.snooze_hours?` for ${m.snooze_hours} h`:'')})}
 if(m.priority_id!==null)steps.push({text:'Priority → '+label(nameOf(l.priorities,m.priority_id,'#'+m.priority_id))})
 if(m.owner==='me')steps.push({text:'Assign to whoever applies it'})
 if(m.owner==='unassign')steps.push({text:'Unassign'})
 if(m.owner==='agent')steps.push({text:'Assign to '+nameOf(l.agents,m.owner_id,'agent #'+m.owner_id)})
 if(m.team_id)steps.push({text:'Give to team '+nameOf(l.teams,m.team_id,'(team removed)')})
 if(m.note_body.trim())steps.push({text:`Private note: “${m.note_body.trim().slice(0,60)}${m.note_body.trim().length>60?'…':''}”`})
 if(m.add_labels.length)steps.push({text:'Add labels: '+m.add_labels.join(', ')})
 if(m.remove_labels.length)steps.push({text:'Remove labels: '+m.remove_labels.join(', ')})
 for(const [id,value] of Object.entries(m.attributes||{}))steps.push({text:`${l.fields?.find(f=>f.id===id)?.label||'Attribute'} → ${value===null?'(cleared)':show(value)}`})
 return steps
}

/** The reason the server would refuse this macro, or ''. */
export function macroProblem(m:MacroDraft,pendingState=false):string{
 const title=m.title.trim()
 if(title.length<2||title.length>120)return 'Give the macro a title of 2–120 characters.'
 if(!m.group_id)return 'Choose a department.'
 if(pendingState&&!m.snooze_hours)return 'A snoozing status needs the number of hours until the ticket comes back.'
 if(m.snooze_hours!==null&&(m.snooze_hours<1||m.snooze_hours>720))return 'Snooze between 1 and 720 hours.'
 if(m.owner==='agent'&&!m.owner_id)return 'Choose the agent the macro assigns to.'
 if(m.team_id&&m.owner!=='keep')return 'A macro either assigns an agent or gives the ticket to a team, not both.'
 if(m.add_labels.some(t=>m.remove_labels.includes(t)))return 'A label cannot be both added and removed.'
 if([...m.add_labels,...m.remove_labels].some(t=>t.length>40))return 'Labels are at most 40 characters.'
 if(m.add_labels.length>10||m.remove_labels.length>10)return 'At most 10 labels to add and 10 to remove.'
 if(m.reply_body.length>10000)return 'The reply is at most 10,000 characters.'
 if(!macroSteps(m).length)return 'Choose at least one thing for the macro to do.'
 return ''
}

/** The body the server takes (snooze hours only with a snoozing status; agent only when assigning to one). */
export function macroPayload(m:MacroDraft,pendingState=false):MacroDraft{
 // Only the editable fields: an edited macro also carries id, version and created_at, which the server refuses.
 return {group_id:m.group_id,title:m.title.trim(),state_id:m.state_id,snooze_hours:pendingState?m.snooze_hours:null,priority_id:m.priority_id,
  note_body:m.note_body.trim(),owner:m.owner,owner_id:m.owner==='agent'?m.owner_id:null,team_id:m.team_id||null,
  add_labels:m.add_labels,remove_labels:m.remove_labels,reply_body:m.reply_body.trim(),attributes:m.attributes}
}
