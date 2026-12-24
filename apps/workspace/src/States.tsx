import type {HTMLAttributes,ReactNode} from 'react'
import {Inbox,LoaderCircle} from 'lucide-react'

/** Wave 4 (D12/D13) + Wave 3/4 integration: the ONE loading and
 * empty-state system. LoadingState: skeleton rows for lists/tables, a
 * labelled status line for panels. EmptyState: icon, one line of
 * explanation, one action; `compact` for cards/panels, children may be
 * the migrated legacy content (heading, copy, action) as-is.
 * Every screen uses these — no legacy .desk-empty/.analytics-empty/…
 * call sites remain (asserted in wave34-integration tests). */
export function LoadingState({label='Loading…',variant='status',rows=5,compact=false,className,children,...rest}:
 {label?:string;variant?:'status'|'skeleton';rows?:number;compact?:boolean;children?:ReactNode}&HTMLAttributes<HTMLDivElement>){
 if(variant==='skeleton')return <div className={'cx-loading cx-loading-skeleton'+(className?' '+className:'')} role="status" aria-busy="true" aria-label={label} {...rest}>
  {Array.from({length:rows},(_,i)=><div key={i} className="cx-skeleton-row" aria-hidden="true"><span className="cx-skeleton cx-skeleton-avatar"/><span className="cx-skeleton-lines"><span className="cx-skeleton cx-skeleton-line"/><span className="cx-skeleton cx-skeleton-line cx-skeleton-line-short"/></span></div>)}
  <span className="sr-only">{label}</span></div>
 return <div className={'cx-loading'+(compact?' cx-loading-compact':'')+(className?' '+className:'')} role="status" aria-busy="true" {...rest}>
  <LoaderCircle size={18} className="spin" aria-hidden="true"/>{children??label}</div>
}

export function EmptyState({icon,title,children,action,compact=false,...rest}:
 {icon?:ReactNode;title?:string;children?:ReactNode;action?:ReactNode;compact?:boolean}&HTMLAttributes<HTMLDivElement>){
 const plain=typeof children==='string'||typeof children==='number'
 return <div className={'cx-empty-state'+(compact?' cx-empty-state-compact':'')} {...rest}>
  <span className="cx-empty-state-icon" aria-hidden="true">{icon??<Inbox size={compact?20:26}/>}</span>
  {title&&<h2>{title}</h2>}
  {plain?<p>{children}</p>:children}
  {action&&<div className="cx-empty-state-action">{action}</div>}
 </div>
}
