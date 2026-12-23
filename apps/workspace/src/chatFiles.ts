// Round 2.5 — helpers shared by the visitor widget and the agent's live-chat panel.

export type ChatFile={name:string;type:string;size:number;path:string}
export const CHAT_FILE_ACCEPT='.png,.jpg,.jpeg,.pdf,.txt,image/png,image/jpeg,application/pdf,text/plain'

/** Why a chosen file cannot be sent, or '' (the server checks again, with the scanner). */
export function chatFileProblem(name:string,size:number,maxMb=5){
 if(!/\.(png|jpe?g|pdf|txt)$/i.test(name))return 'Send a PNG or JPEG picture, a PDF or a text file.'
 if(size<=0)return 'This file is empty.'
 if(size>maxMb*1024*1024)return `Files can be at most ${maxMb} MB.`
 if(name.length>180||/[\\/:]/.test(name))return 'Rename the file first (no slashes or colons).'
 return ''
}

/** Where the browser fetches a chat file (paths come from the server). */
export function chatFileHref(path:string){return path.startsWith('/chat/')?'/priyo/cx'+path:''}

export function fileSize(bytes:number){return bytes<1024?bytes+' B':bytes<1024*1024?Math.round(bytes/1024)+' KB':(bytes/1024/1024).toFixed(1)+' MB'}

export function isPicture(type:string){return type==='image/png'||type==='image/jpeg'}

/** Send a "typing" signal now? At most every 2.5 s while typing; "stopped" only after a "typing". */
export function typingSignal(lastSent:number|null,now:number,typing:boolean){
 if(typing)return lastSent===null||now-lastSent>=2500
 return lastSent!==null
}

export function readBase64(file:File):Promise<string>{
 return new Promise((resolve,reject)=>{
  const reader=new FileReader()
  reader.onload=()=>{const value=String(reader.result||'');resolve(value.slice(value.indexOf(',')+1))}
  reader.onerror=()=>reject(new Error('The file could not be read.'))
  reader.readAsDataURL(file)
 })
}
