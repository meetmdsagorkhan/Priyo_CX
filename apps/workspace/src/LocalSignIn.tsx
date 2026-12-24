import {useEffect, useRef, useState, type FormEvent} from 'react'
import {KeyRound, LoaderCircle, LogIn, Mail, ShieldCheck} from 'lucide-react'
import {api, ApiError} from './types'

/* Sign-in for Priyo's own lightweight core (BRIDGE_CORE_BACKEND=local).
   Modes: password sign-in, the 6-digit code step, "forgot password",
   and choosing a password from an emailed or invite link (#reset=TOKEN).
   The reset token lives in the URL fragment, which browsers never send
   to a server, and is removed from the address bar once read. */

type Mode='signin'|'code'|'forgot'|'sent'|'reset'|'done'

function resetToken():string{
 const match=location.hash.match(/^#reset=([A-Za-z0-9_-]{20,200})$/)
 return match?match[1]:''
}

// audience 'customer' is the customer portal's own sign-in: customer wording, no staff menus in messages, and
// embedded renders only the form card (the portal page supplies the wordmark and its own heading).
export default function LocalSignIn({onSignedIn,audience='staff',embedded=false,emailConfigured}:{onSignedIn:()=>Promise<void>|void;audience?:'staff'|'customer';embedded?:boolean;emailConfigured?:boolean}){
 const customer=audience==='customer'
 const [token,setToken]=useState(resetToken)
 const [mode,setMode]=useState<Mode>(token?'reset':'signin')
 // A set-password link opened in a tab that already shows the helpdesk only changes the address: pick it up then too.
 useEffect(()=>{const onHash=()=>{const next=resetToken();if(next){setToken(next);setMode('reset');setError('');setNotice('')}};window.addEventListener('hashchange',onHash);return()=>window.removeEventListener('hashchange',onHash)},[])
 const [email,setEmail]=useState('')
 const [password,setPassword]=useState('')
 const [confirm,setConfirm]=useState('')
 const [code,setCode]=useState('')
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')
 const first=useRef<HTMLInputElement>(null)

 useEffect(()=>{if(token)history.replaceState(null,'',location.pathname+location.search)},[token])
 useEffect(()=>{first.current?.focus()},[mode])

 async function run(action:()=>Promise<void>){
  setBusy(true);setError('')
  try{await action()}
  catch(e){
   const detail=e instanceof ApiError?e.detail as {mfa_required?:boolean}|undefined:undefined
   if(detail&&typeof detail==='object'&&detail.mfa_required&&mode==='signin'){setMode('code');setCode('');return}
   setError((e as Error).message)
  }
  finally{setBusy(false)}
 }

 const signIn=()=>run(async()=>{
  await api('/auth/login','POST',{email:email.trim(),password,...(mode==='code'?{code:code.trim()}:{})})
  setPassword('');setCode('')
  await onSignedIn()
 })
 const forgot=()=>run(async()=>{
  try{
   const res=await api<{message:string}>('/auth/password/forgot','POST',{email:email.trim()})
   setNotice(res.message);setMode('sent')
  }catch(e){
   // The server's 503 names a staff menu; a customer is told whom to ask instead.
   if(customer&&e instanceof ApiError&&e.status===503)throw new Error('Password emails cannot be sent yet. Contact Priyo Support and ask for a link to set your password.')
   throw e
  }
 })
 const reset=()=>run(async()=>{
  if(password!==confirm)throw new Error('The two passwords are not the same.')
  const res=await api<{message:string}>('/auth/password/reset','POST',{token,password})
  setPassword('');setConfirm('');setNotice(res.message);setMode('done')
 })

 const submit=(e:FormEvent)=>{e.preventDefault();if(busy)return;if(mode==='forgot')void forgot();else if(mode==='reset')void reset();else void signIn()}
 const heading={signin:customer?'Sign in to your support account':'Sign in to Priyo Helpdesk',code:'Enter your sign-in code',forgot:'Reset your password',sent:'Check your email',reset:'Choose your password',done:'Password saved'}[mode]

 const card=<section className={'local-signin'+(embedded?' local-signin-embedded':'')} aria-labelledby="local-signin-title">
   {!embedded&&<span className="signin-icon">{mode==='code'?<ShieldCheck size={28}/>:mode==='forgot'||mode==='sent'?<Mail size={28}/>:mode==='reset'?<KeyRound size={28}/>:<LogIn size={28}/>}</span>}
   {embedded?<h2 id="local-signin-title">{heading}</h2>:<h1 id="local-signin-title">{heading}</h1>}
   {(mode==='sent'||mode==='done')?<>
    <p role="status">{notice}</p>
    <button type="button" className="desk-primary" onClick={()=>{setNotice('');setMode('signin')}}>Back to sign in</button>
   </>:<form onSubmit={submit} noValidate>
   {error&&<p className="desk-error" role="alert">{error}</p>}
    {mode==='code'&&<p>Open your authenticator app and enter the current 6-digit code for Priyo Helpdesk.</p>}
    {mode==='forgot'&&(customer&&emailConfigured===false
     ?<p>Password emails cannot be sent yet because no mailbox is set up for sending. Contact Priyo Support — send a guest request above — and ask for a link to set your password.</p>
     :<p>Enter your {customer?'':'work '}email address. If it has an account, we will send a link that works for 30 minutes.</p>)}
    {mode==='reset'&&<p>Use at least 10 characters. A few unrelated words make a strong password that is easy to remember.</p>}
    {(mode==='signin'||mode==='forgot')&&<label className="local-signin-field">Email address
     <input ref={first} type="email" autoComplete="username" required value={email} onChange={e=>setEmail(e.target.value)} disabled={busy}/>
    </label>}
    {(mode==='signin'||mode==='reset')&&<label className="local-signin-field">{mode==='reset'?'New password':'Password'}
     <input ref={mode==='reset'?first:undefined} type="password" autoComplete={mode==='reset'?'new-password':'current-password'} required minLength={mode==='reset'?10:1} value={password} onChange={e=>setPassword(e.target.value)} disabled={busy}/>
    </label>}
    {mode==='reset'&&<label className="local-signin-field">Repeat the new password
     <input type="password" autoComplete="new-password" required value={confirm} onChange={e=>setConfirm(e.target.value)} disabled={busy}/>
    </label>}
    {mode==='code'&&<label className="local-signin-field">6-digit code
     <input ref={first} inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={e=>setCode(e.target.value.replace(/\D/g,''))} disabled={busy}/>
    </label>}
     <div className="local-signin-actions">
     {!(mode==='forgot'&&customer&&emailConfigured===false)&&<button type="submit" className="desk-primary" disabled={busy||(mode==='code'&&code.length!==6)}>
      {busy?<LoaderCircle className="spin" size={16}/>:null}
      {mode==='forgot'?'Send reset link':mode==='reset'?'Save password':mode==='code'?'Verify and sign in':'Sign in'}
     </button>}
     {mode==='signin'&&<button type="button" className="local-signin-link" onClick={()=>{setError('');setMode('forgot')}}>Forgot password?</button>}
     {(mode==='forgot'||mode==='code')&&<button type="button" className="local-signin-link" onClick={()=>{setError('');setMode('signin')}}>Back to sign in</button>}
    </div>
   </form>}
  </section>
 if(embedded)return card
 return<div className="desk-signin">
  <div className="desk-wordmark"><span>P</span>Priyo <b>Helpdesk</b></div>
  {card}
 </div>
}
