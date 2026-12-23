import {api} from './types'

// Staff see ticket numbers (#10002); the server keys tickets by an internal id. Every form that asks for a ticket
// takes the number and turns it into the id here, so "10002" never reaches the server as id 10002.
export async function ticketByNumber(typed:string):Promise<{id:number;number:string}>{
 const value=typed.trim().replace(/^#/,'')
 if(!/^\d+$/.test(value))throw new Error('Type a ticket number, for example 10002.')
 const data=await api<{items:{id:number;number:string}[]}>('/desk/tickets?'+new URLSearchParams({view:'all',q:'number:'+value,page:'1'}))
 const hit=data.items.find(t=>String(t.number)===value)
 if(!hit)throw new Error(`No ticket #${value} that you can see.`)
 return {id:hit.id,number:String(hit.number)}
}

/** The internal id for an optional ticket-number field: null when it was left empty. */
export async function ticketIdFor(typed:string):Promise<number|null>{
 return typed.trim()?(await ticketByNumber(typed)).id:null
}

/** The number staff see for an internal id (links into a form carry the id, as ?ticket=3). */
export async function ticketNumberOf(id:string|number):Promise<string>{
 // The list search is one light query; the ticket detail would read its whole conversation.
 const data=await api<{items:{id:number;number:string|number}[]}>('/desk/tickets?'+new URLSearchParams({view:'all',q:'id:'+id,page:'1'}))
 const hit=data.items.find(t=>String(t.id)===String(id))
 if(!hit)throw new Error('This ticket is not visible to you.')
 return String(hit.number)
}
