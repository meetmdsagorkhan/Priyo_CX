import {useEffect,useState} from 'react'
import {CheckCircle2,UserPlus} from 'lucide-react'
import {api,ApiError} from './types'
import {validateRegistration} from './inc28Validation'
import './zoho-inc28.css'

/** Increment 28 — customer self-registration for the portal.
 *
 * Replaces the native `/#signup` link with Priyo's own flow: the
 * customer enters their name, email and password; the bridge
 * creates the account and sends a confirmation link (test-fake mail
 * until a live provider lands — see increment-28/README.md). The
 * password is never stored by the bridge.
 *
 * Two screens: the form, then either the "check your email" note
 * or — when mounted with a `token` from `#portal?verify=…` — the
 * confirmation result. A failed confirmation explains itself and
 * offers the form again; nothing here invents an account state.
 */
export default function PortalRegister({token,emailConfigured}:{token?:string|null;emailConfigured?:boolean}){
 const [firstname,setFirstname]=useState('')
 const [lastname,setLastname]=useState('')
 const [email,setEmail]=useState('')
 const [password,setPassword]=useState('')
 const [confirm,setConfirm]=useState('')
 const [error,setError]=useState('')
 const [busy,setBusy]=useState(false)
 const [created,setCreated]=useState('')
 const [confirmationRequired,setConfirmationRequired]=useState<boolean|null>(null)
 const [verifying,setVerifying]=useState(!!token)
 const [verified,setVerified]=useState('')
 useEffect(()=>{
  if(!token)return
  let alive=true
  setVerifying(true)
  setError('')
  api<{status:string;email?:string}>('/portal/register/verify','POST',{token})
   .then(data=>{if(alive)setVerified(data.email??'')})
   .catch(e=>{if(alive)setError(e instanceof ApiError&&e.status===410?'This confirmation link has expired. Register again to get a new one.':(e as Error).message)})
   .finally(()=>{if(alive)setVerifying(false)})
  return ()=>{alive=false}
 },[token])
 async function submit(){
  const problem=validateRegistration({firstname,lastname,email,password,confirm})
  if(problem){setError(problem);return}
  if(busy)return
  setBusy(true)
  setError('')
  try{
   const data=await api<{status:string;email:string;message:string;confirmation_required?:boolean}>('/portal/register','POST',{firstname:firstname.trim(),lastname:lastname.trim(),email:email.trim(),password})
   setConfirmationRequired(data.confirmation_required===true)
   setCreated(data.email)
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }
 if(token){
  return <section className="inc28-portal" aria-label="Confirm your account">
   <h2>Confirm your account</h2>
   {verifying?<p role="status">Confirming your account…</p>
    :verified?<><p className="inc28-portal-ok" role="status"><CheckCircle2 size={16}/> Your account for {verified} is confirmed. You can sign in now.</p></>
    :<><div className="desk-error" role="alert">{error||'This confirmation link could not be confirmed.'}</div><p>Register again below{emailConfigured?' and a new confirmation link will be sent':''}.</p><PortalRegister emailConfigured={emailConfigured}/></>}
  </section>
 }
 if(created){
  // Honest confirmation state (A2-D-11): an email is only mentioned
  // when the server actually sent one and requires it.
  return <section className="inc28-portal" aria-label="Account created">
   <h2>{confirmationRequired?'Check your email':'Account created'}</h2>
   <p className="inc28-portal-ok" role="status"><CheckCircle2 size={16}/> Your account for {created} was created.</p>
   {confirmationRequired
    ?<p>Open the confirmation link in the email we sent — it works for 24 hours. Sign-in waits until your email is confirmed.</p>
    :<p>You can sign in now. Email confirmation is not set up yet, so your email address is not confirmed — double-check it is correct, because replies go there.</p>}
  </section>
 }
 return <section className="inc28-portal" aria-label="Create a customer account">
  <h2><UserPlus size={18}/> Create a customer account</h2>
  <p>One account for your support requests with Priyo. Your email address is your sign-in name.{emailConfigured===false?' Email confirmation is not set up yet, so your address will not be confirmed when you register.':emailConfigured?' We email a confirmation link, and sign-in waits until you open it.':''}</p>
  <form onSubmit={e=>{e.preventDefault();void submit()}}>
   {error&&<p className="desk-error" role="alert">{error}</p>}
   <label>First name<input value={firstname} maxLength={80} autoComplete="given-name" disabled={busy} onChange={e=>setFirstname(e.target.value)}/></label>
   <label>Last name<input value={lastname} maxLength={80} autoComplete="family-name" disabled={busy} onChange={e=>setLastname(e.target.value)}/></label>
   <label>Email address<input type="email" value={email} maxLength={254} autoComplete="email" disabled={busy} onChange={e=>setEmail(e.target.value)}/></label>
   <label>Password<input type="password" value={password} maxLength={200} autoComplete="new-password" disabled={busy} onChange={e=>setPassword(e.target.value)}/><small>At least 10 characters, with a letter and a number.</small></label>
   <label>Repeat password<input type="password" value={confirm} maxLength={200} autoComplete="new-password" disabled={busy} onChange={e=>setConfirm(e.target.value)}/></label>
   <button type="submit" className="desk-primary" disabled={busy}>{busy?'Creating your account…':'Create account'}</button>
  </form>
 </section>
}
