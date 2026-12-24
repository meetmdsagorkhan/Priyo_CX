import {useEffect,useState} from 'react'
import {CheckCircle2,Circle,HelpCircle} from 'lucide-react'
import {api} from './types'

type Step={key:string;label:string;href:string;status:'done'|'todo'|'unknown';detail:string}
type Guide={label:string;href:string}
type Checklist={steps:Step[];done:number;total:number;complete:boolean;guides:Guide[]}

/** First-run setup checklist (connect channel → invite team → send a
 *  test → go live), driven by real server state from
 *  GET /cx/desk/onboarding — never by a local checkbox. Hidden once
 *  complete; an unreadable state says so instead of guessing. */
export default function OnboardingChecklist(){
 const [data,setData]=useState<Checklist|null>(null)
 const [error,setError]=useState('')
 useEffect(()=>{
  let current=true
  void api<Checklist>('/desk/onboarding')
   .then(value=>{if(current)setData(value)})
   .catch(e=>{if(current)setError((e as Error).message)})
  return()=>{current=false}
 },[])
 if(error)return <section className="onboarding-checklist" aria-label="Setup checklist"><h2>Getting set up</h2><p role="status">Setup progress could not be read ({error}). Open Setup to connect a channel and invite your team.</p><p className="onboarding-guides"><a href="#setup/channels/email">Connect a channel</a><a href="#setup/helpdesk/staff-and-departments">Invite your team</a><a href="#widget-admin">Support widget</a></p></section>
 if(!data)return null
 if(data.complete)return null
 return <section className="onboarding-checklist" aria-label="Setup checklist">
  <h2>Getting set up · {data.done} of {data.total} done</h2>
  <p>Connect a channel, invite your team, send a test, then go live. Each step reflects the real state of this workspace.</p>
  <ol>{data.steps.map(step=><li key={step.key} className={step.status}>
   <span className="onboarding-state" aria-hidden="true">{step.status==='done'?<CheckCircle2 size={16}/>:step.status==='unknown'?<HelpCircle size={16}/>:<Circle size={16}/>}</span>
   <span><a href={step.href}>{step.label}</a>{step.status==='done'?' — done':step.status==='unknown'?' — could not check':''}<small>{step.detail}</small></span>
  </li>)}</ol>
  <p className="onboarding-guides">{data.guides.map(guide=><a key={guide.href+guide.label} href={guide.href}>{guide.label}</a>)}</p>
 </section>
}
