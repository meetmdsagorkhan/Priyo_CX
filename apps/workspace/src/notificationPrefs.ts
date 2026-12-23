// Round 2.8 — notification choices (bell, email, browser) and the rules for browser pop-ups.
export type Way='bell'|'email'|'browser'
export type KindPref={key:string;label:string;bell:boolean;email:boolean;browser:boolean;email_available:boolean;email_why_not:string}
export type PrefsResponse={kinds:KindPref[];email_address:string}
export type BellItem={id:string;kind:string;title:string;href:string;updated_at:string}
export type Permission='unsupported'|'default'|'granted'|'denied'

export const PREFS_PATH='/desk/me/notification-preferences'

/** The payload for PUT: only the three choices per kind; the browser needs the bell. */
export function prefsPayload(kinds:KindPref[]){
 return {preferences:Object.fromEntries(kinds.map(k=>[k.key,{bell:k.bell,email:k.email,browser:k.bell&&k.browser}]))}
}

/** Change one choice; turning the bell off also turns the browser pop-up off. */
export function toggle(kinds:KindPref[],key:string,way:Way,value:boolean):KindPref[]{
 return kinds.map(k=>{if(k.key!==key)return k;const next={...k,[way]:value};if(way==='bell'&&!value)next.browser=false;return next})
}

export function browserPermission(scope:{Notification?:{permission:string}}=globalThis as never):Permission{
 const n=scope.Notification
 if(!n)return 'unsupported'
 return n.permission==='granted'||n.permission==='denied'?n.permission:'default'
}

/** Bell items to show as browser pop-ups: new since last look, a kind the agent wants, only while Priyo is not in front. */
export function popUps(items:BellItem[],seen:Set<string>,wanted:Set<string>,inFront:boolean,max=3):BellItem[]{
 if(inFront)return []
 return items.filter(i=>!seen.has(i.id)&&wanted.has(i.kind)).slice(0,max)
}

export function wantedKinds(kinds:KindPref[]):Set<string>{
 return new Set(kinds.filter(k=>k.bell&&k.browser).map(k=>k.key))
}
