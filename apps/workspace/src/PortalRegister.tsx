import {useEffect,useState} from 'react'
import {CheckCircle2,LogIn,UserPlus} from 'lucide-react'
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
export default function PortalRegister({token}:{token?:string|null}){
 const [firstname,setFirstname]=useState('')
 const [lastname,setLastname]=useState('')
 const [email,setEmail]=useState('')
 const [password,setPassword]=useState('')
 const [confirm,setConfirm]=useState('')
 const [error,setError]=useState('')
 const [busy,setBusy]=useState(false)
 const [created,setCreated]=useState('')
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
   const data=await api<{status:string;email:string;message:string}>('/portal/register','POST',{firstname:firstname.trim(),lastname:lastname.trim(),email:email.trim(),password})
   setCreated(data.email)
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }
 if(token){
  return <section className="inc28-portal" aria-label="Confirm your account">
   <h2>Confirm your account</h2>
   {verifying?<p role="status">Confirming your account…</p>
    :verified?<><p className="inc28-portal-ok" role="status"><CheckCircle2 size={16}/> Your account for {verified} is confirmed.</p><a className="desk-primary" href="/"><LogIn size={16}/> Sign in to your requests</a></>
    :<><div className="desk-error" role="alert">{error||'This confirmation link could not be confirmed.'}</div><p>Register again below and a new confirmation link will be sent.</p><PortalRegister/></>}
  </section>
 }
 if(created){
  return <section className="inc28-portal" aria-label="Account created">
   <h2>Check your email</h2>
   <p className="inc28-portal-ok" role="status"><CheckCircle2 size={16}/> Your account for {created} was created.</p>
   <p>Open the confirmation link in the email we sent — it works for 24 hours. Then sign in to follow your requests.</p>
   <a className="desk-primary" href="/"><LogIn size={16}/> Back to sign in</a>
  </section>
 }
 return <section className="inc28-portal" aria-label="Create a customer account">
  <h2><UserPlus size={18}/> Create a customer account</h2>
  <p>One account for your support requests with Priyo. Your email address is your sign-in name.</p>
  <form onSubmit={e=>{e.preventDefault();void submit()}}>
   <label>First name<input value={firstname} maxLength={80} autoComplete="given-name" disabled={busy} onChange={e=>setFirstname(e.target.value)}/></label>
   <label>Last name<input value={lastname} maxLength={80} autoComplete="family-name" disabled={busy} onChange={e=>setLastname(e.target.value)}/></label>
   <label>Email address<input type="email" value={email} maxLength={254} autoComplete="email" disabled={busy} onChange={e=>setEmail(e.target.value)}/></label>
   <label>Password<input type="password" value={password} maxLength={200} autoComplete="new-password" disabled={busy} onChange={e=>setPassword(e.target.value)}/><small>At least 10 characters, with a letter and a number.</small></label>
   <label>Repeat password<input type="password" value={confirm} maxLength={200} autoComplete="new-password" disabled={busy} onChange={e=>setConfirm(e.target.value)}/></label>
   {error&&<p className="desk-error" role="alert">{error}</p>}
   <button type="submit" className="desk-primary" disabled={busy}>{busy?'Creating your account…':'Create account'}</button>
  </form>
  <p><a href="/">Back to sign in</a></p>
 </section>
}
