// Round 2.4 — the agent's own reply signature (Setup › Personal). The server adds it below email, web and
// messenger replies when "Add my signature" is ticked in the composer; private notes never get it.
import {useEffect,useState} from 'react'
import {LoadingState} from './States'
import {api} from './types'
import {Field,Section} from './SetupShared'

export const MAX_SIGNATURE=1000
export function signaturePreview(text:string,name:string){return text.replace(/\r\n/g,'\n').trim().split('{agent_name}').join(name)}

export default function MySignature({name}:{name:string}){
 const [text,setText]=useState('');const [defaultOn,setDefaultOn]=useState(true)
 const [state,setState]=useState<'loading'|'ready'|'error'>('loading')
 const [saving,setSaving]=useState(false);const [message,setMessage]=useState('');const [problem,setProblem]=useState('')
 useEffect(()=>{let live=true
  api<{text:string;default_on:boolean}>('/desk/me/signature').then(s=>{if(live){setText(s.text);setDefaultOn(s.default_on);setState('ready')}}).catch(()=>{if(live)setState('error')})
  return()=>{live=false}},[])
 async function save(e:React.FormEvent){
  e.preventDefault();setMessage('');setProblem('')
  if(text.length>MAX_SIGNATURE){setProblem(`A signature can be at most ${MAX_SIGNATURE} characters.`);return}
  setSaving(true)
  try{const saved=await api<{text:string;default_on:boolean}>('/desk/me/signature','PUT',{text,default_on:defaultOn});setText(saved.text);setMessage(saved.text?'Signature saved. It applies to replies you start from now on.':'Signature removed.')}
  catch(err){setProblem((err as Error).message+' The signature may not have been saved; reload to check.')}
  finally{setSaving(false)}
 }
 const preview=signaturePreview(text,name)
 return<Section title="My signature" blurb="Added below your email, web and messenger replies when “Add my signature” is ticked. Never added to private notes. Only you use it.">
  {state==='loading'?<LoadingState label="Loading your signature…"/>:state==='error'?<p className="cx-setup-error" role="alert">Your signature could not be loaded. Reload the page to try again.</p>:
  <form className="cx-setup-form" onSubmit={e=>void save(e)}>
   <Field label="Signature" hint="Plain text, up to 1,000 characters. {agent_name} becomes your name."><textarea rows={4} maxLength={MAX_SIGNATURE} value={text} disabled={saving} onChange={e=>setText(e.target.value)} placeholder={'Regards,\n{agent_name}\nPriyo Support'}/></Field>
   <label className="inc16-check"><input type="checkbox" checked={defaultOn} disabled={saving} onChange={e=>setDefaultOn(e.target.checked)}/> Tick “Add my signature” for new replies</label>
   {preview?<div className="cx-signature-preview"><span>Preview</span><pre>{'-- \n'+preview}</pre></div>:<p className="cx-setup-hint">No signature yet.</p>}
   {problem?<p className="cx-setup-error" role="alert">{problem}</p>:message?<p className="cx-setup-notice" role="status">{message}</p>:null}
   <button className="cx-setup-primary" type="submit" disabled={saving}>{saving?'Saving…':'Save signature'}</button>
  </form>}
 </Section>
}
