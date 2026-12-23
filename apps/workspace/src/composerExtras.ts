// Round 2.4 — pure helpers for the composer extras ("/" saved replies, emoji).

/** The "/word" being typed at the caret: a slash at the start of a line or after a space, then no space. */
export function slashQuery(body:string,cursor:number):{start:number;query:string}|null{
 const before=body.slice(0,Math.max(0,Math.min(body.length,cursor)))
 const match=/(^|[\s])\/([^\s/]{0,40})$/.exec(before)
 if(!match)return null
 return {start:before.length-match[2].length-1,query:match[2]}
}

/** Replace "/word" (from start to the caret) with the reply text; returns the new body and caret. */
export function applySlash(body:string,start:number,cursor:number,text:string):{body:string;cursor:number}{
 const next=body.slice(0,start)+text+body.slice(cursor)
 if(next.length>40000)throw new Error('This reply would make the draft longer than 40,000 characters. Shorten the draft first.')
 return {body:next,cursor:start+text.length}
}

/** Insert text at the caret (emoji). */
export function insertAt(body:string,start:number,end:number,text:string):{body:string;cursor:number}{
 const from=Math.max(0,Math.min(body.length,start));const to=Math.max(from,Math.min(body.length,end))
 return {body:body.slice(0,from)+text+body.slice(to),cursor:from+text.length}
}

/** A small, support-appropriate set; no dependency and no network. */
export const EMOJI:{char:string;name:string}[]=[
 {char:'🙂',name:'slight smile'},{char:'😊',name:'smile'},{char:'😀',name:'grin'},{char:'😉',name:'wink'},
 {char:'🙏',name:'thank you'},{char:'👍',name:'thumbs up'},{char:'👌',name:'ok'},{char:'👋',name:'wave'},
 {char:'🎉',name:'celebrate'},{char:'✅',name:'done'},{char:'✔️',name:'check'},{char:'❌',name:'no'},
 {char:'⚠️',name:'warning'},{char:'ℹ️',name:'information'},{char:'❗',name:'important'},{char:'❓',name:'question'},
 {char:'⏳',name:'waiting'},{char:'⏰',name:'time'},{char:'📅',name:'date'},{char:'📞',name:'phone'},
 {char:'📧',name:'email'},{char:'💬',name:'message'},{char:'📎',name:'attachment'},{char:'🔒',name:'secure'},
 {char:'💳',name:'card'},{char:'💰',name:'money'},{char:'🚚',name:'delivery'},{char:'📦',name:'package'},
 {char:'🔧',name:'fix'},{char:'💡',name:'idea'},{char:'❤️',name:'heart'},{char:'😔',name:'sorry'},
]

/** Emoji whose name contains the search (all when empty). */
export function findEmoji(search:string){const q=search.trim().toLowerCase();return q?EMOJI.filter(e=>e.name.includes(q)):EMOJI}
