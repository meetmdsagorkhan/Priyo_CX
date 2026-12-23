import {useEffect,useState} from 'react'
import {ticketNumberOf} from './ticketNumber'

// Records keep the internal ticket id; staff know the ticket by its number (#10003). Each number is read once per
// page; a ticket the agent cannot see (another department, deleted) is remembered too and shown as "—".
const known=new Map<string,Promise<string|null>>()
export function numberFor(id:number|string){const key=String(id);if(!known.has(key))known.set(key,ticketNumberOf(key).catch(()=>null));return known.get(key)!}

/** The number of the ticket with this internal id, e.g. 10003 (prefix "#" yourself). */
export default function TicketNo({id}:{id:number|string|null}){
 const [number,setNumber]=useState<string|null|undefined>(undefined)
 useEffect(()=>{let current=true;setNumber(undefined);if(id==null){setNumber(null);return}numberFor(id).then(n=>{if(current)setNumber(n)});return()=>{current=false}},[id])
 if(number===undefined)return <span aria-busy="true">…</span>
 if(number===null)return <span title="This ticket is not visible to you">—</span>
 return <span>{number}</span>
}
