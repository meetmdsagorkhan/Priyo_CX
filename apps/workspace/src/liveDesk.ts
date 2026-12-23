// One live connection per browser tab to /priyo/cx/desk/stream (local core only). The server sends hints,
// never ticket content: which tickets changed, and that new notifications exist. Screens re-read
// through the normal API. If the stream is not offered (404, Zammad mode) nothing happens.
type Listener={ticket?:(ids:number[])=>void;notification?:()=>void}

const listeners=new Set<Listener>()
let source:EventSource|null=null

function connect(){
 if(source||typeof EventSource==='undefined')return
 source=new EventSource('/priyo/cx/desk/stream',{withCredentials:true})
 source.addEventListener('ticket',e=>{try{const ids=(JSON.parse((e as MessageEvent).data).ids||[]).filter((v:unknown)=>typeof v==='number');for(const l of listeners)l.ticket?.(ids)}catch{/* a malformed hint is ignored */}})
 source.addEventListener('notification',()=>{for(const l of listeners)l.notification?.()})
 // A closed stream (404, signed out) is not reopened here; the next subscription tries again.
 source.onerror=()=>{if(source&&source.readyState===EventSource.CLOSED){source=null}}
}

export function subscribeLiveDesk(listener:Listener):()=>void{
 listeners.add(listener);connect()
 return()=>{listeners.delete(listener);if(!listeners.size&&source){source.close();source=null}}
}
