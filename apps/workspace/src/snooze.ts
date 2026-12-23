// Pure helpers for snoozing (tested in tests/snooze.test.mjs).

export function snoozePresets(now:Date):{label:string;at:Date}[]{
 const inHour=new Date(now.getTime()+60*60*1000)
 const tomorrow=new Date(now);tomorrow.setDate(now.getDate()+1);tomorrow.setHours(9,0,0,0)
 const monday=new Date(now);const days=((8-now.getDay())%7)||7;monday.setDate(now.getDate()+days);monday.setHours(9,0,0,0)
 return [{label:'In 1 hour',at:inHour},{label:'Tomorrow 9:00',at:tomorrow},{label:'Next Monday 9:00',at:monday}]
}

// <input type="datetime-local"> gives local wall time without a zone; the server needs an instant.
export function toIsoFromLocalInput(value:string):string|null{
 if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(value))return null
 const date=new Date(value)
 return Number.isNaN(date.getTime())?null:date.toISOString()
}

export function pendingTimeLabel(value:string|null|undefined):string{
 if(!value)return 'no time set'
 const date=new Date(value)
 return Number.isNaN(date.getTime())?'no time set':'until '+date.toLocaleString([], {weekday:'short',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})
}
