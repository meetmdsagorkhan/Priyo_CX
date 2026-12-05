/** Increment 28 — pure helpers for live presence and the customer
 *  portal account flows. No network, no DOM: the node tests exercise
 *  these directly. Wording is Priyo's own; nothing here copies Zoho
 *  Desk's labels.
 */

/** A password is strong enough for a customer account: at least 10
 *  characters, with a letter and a number. The bridge enforces the
 *  same rule server-side; this copy only avoids a round trip. */
export function validatePassword(password:string):string|null{
 if(password.length<10)return 'Choose a password of at least 10 characters.'
 if(!/[A-Za-z]/.test(password)||!/[0-9]/.test(password))return 'Choose a password with a letter and a number.'
 return null
}

const emailPattern=/^[^\s@<>\x00-\x1f\x7f,;]+@[^\s@<>\x00-\x1f\x7f,;]+\.[^\s@<>\x00-\x1f\x7f,;]+$/

export function validateEmail(email:string):string|null{
 if(!emailPattern.test(email.trim()))return 'Enter a valid email address.'
 return null
}

export type RegistrationInput={firstname:string;lastname:string;email:string;password:string;confirm:string}

export function validateRegistration(input:RegistrationInput):string|null{
 if(!input.firstname.trim()||!input.lastname.trim())return 'Enter your first and last name.'
 const emailError=validateEmail(input.email)
 if(emailError)return emailError
 const passwordError=validatePassword(input.password)
 if(passwordError)return passwordError
 if(input.password!==input.confirm)return 'The two passwords do not match.'
 return null
}

export function validateRecovery(email:string):string|null{
 return validateEmail(email)
}

export type ResetInput={password:string;confirm:string}

export function validateReset(input:ResetInput):string|null{
 const passwordError=validatePassword(input.password)
 if(passwordError)return passwordError
 if(input.password!==input.confirm)return 'The two passwords do not match.'
 return null
}

export type PresentAgent={agent_id:number;agent_name:string;mode:'viewing'|'editing';since:string;last_seen:string}

/** Whole minutes since an agent's presence started, or null when the
 *  timestamp cannot be parsed. Never negative: a clock-skewed
 *  `since` reads as 0, not as a confusing negative age. */
export function presenceAgeMinutes(since:string, nowMs=Date.now()):number|null{
 const sinceMs=Date.parse(since)
 if(Number.isNaN(sinceMs))return null
 return Math.max(0,Math.floor((nowMs-sinceMs)/60000))
}

/** One line for the presence banner: who is here, what they are
 *  doing, and for how long. Best-effort wording — the banner warns,
 *  it never claims to know exactly what the other agent is doing. */
export function presenceLine(agent:PresentAgent, nowMs=Date.now()):string{
 const age=presenceAgeMinutes(agent.since,nowMs)
 const doing=agent.mode==='editing'?'is editing this request':'is viewing this request'
 const ageText=age===null?'':age<1?' (just arrived)':age===1?' (here 1 min)':` (here ${age} min)`
 return `${agent.agent_name} ${doing}${ageText}`
}

/** Read a portal account token out of the location hash
 *  (`#portal?verify=…` or `#portal?reset=…`). Returns nulls when
 *  there is no token, so the portal falls back to its normal
 *  sign-in links. */
export function portalTokenFromHash(hash:string):{verify:string|null;reset:string|null}{
 const query=hash.split('?')[1]??''
 const params=new URLSearchParams(query)
 return {verify:params.get('verify'),reset:params.get('reset')}
}
