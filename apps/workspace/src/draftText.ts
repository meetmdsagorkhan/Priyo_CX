export type DraftMode='note'|'email'|'web'|'chat'|'channel'
export function restoreDraftMode(savedMode:string|null,hasDraft:boolean,canReplyEmail:boolean,internalKnowledge:boolean,canReplyWeb=false,canReplyChat=false,canReplyChannel=false):DraftMode{
 if(internalKnowledge)return 'note'
 if(savedMode==='email'||savedMode==='web'||savedMode==='chat'||savedMode==='channel')return savedMode
 if(!savedMode&&!hasDraft)return canReplyChat?'chat':canReplyChannel?'channel':canReplyWeb?'web':canReplyEmail?'email':'note'
 return 'note'
}
export function canChangeDraftMode(current:DraftMode,next:DraftMode,hasDraft:boolean,hasFiles:boolean,internalKnowledge:boolean){
 return current===next||(!hasFiles&&(next==='note'||(!hasDraft&&!internalKnowledge)))
}
export function insertDraftText(draft:string,text:string,start:number,end:number){
 const from=Math.max(0,Math.min(draft.length,start))
 const to=Math.max(from,Math.min(draft.length,end))
 const body=draft.slice(0,from)+text+draft.slice(to)
 if(body.length>40000)throw new Error('This reply would make the draft longer than 40,000 characters. Shorten the draft first.')
 return {body,cursor:from+text.length}
}
