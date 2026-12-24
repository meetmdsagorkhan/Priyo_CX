// Pure helpers for snoozing (tested in tests/snooze.test.mjs).
//
// Times are wall time in the display timezone (the user's zone, Dhaka by
// default) — "Tomorrow 9:00" wakes at 9:00 there even from a browser set
// to UTC (A2-A-5). Instants sent to the server are UTC ISO.

import {formatDateTime, parseInstant, wallInputToIso, zonedDayAt, zonedWeekday} from './datetime'

export function snoozePresets(now:Date):{label:string;at:Date}[]{
 const inHour=new Date(now.getTime()+60*60*1000)
 const tomorrow=zonedDayAt(now,1,9,0)
 const days=((8-zonedWeekday(now))%7)||7
 const monday=zonedDayAt(now,days,9,0)
 return [{label:'In 1 hour',at:inHour},{label:'Tomorrow 9:00',at:tomorrow},{label:'Next Monday 9:00',at:monday}]
}

// <input type="datetime-local"> gives wall time without a zone; read it in
// the display timezone and send the server the UTC instant.
export function toIsoFromLocalInput(value:string):string|null{
 return wallInputToIso(value)
}

export function pendingTimeLabel(value:string|null|undefined):string{
 if(!value||!parseInstant(value))return 'no time set'
 return 'until '+formatDateTime(value,{labelled:true})
}

/** Only the two snooze states are "snoozed". Plain Pending (waiting on
 *  the customer, no timer) must never be labelled snoozed (A2-A-2). */
export function isSnoozeState(name:string|undefined):boolean{
 return name==='pending reminder'||name==='pending close'
}
