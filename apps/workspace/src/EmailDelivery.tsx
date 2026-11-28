import {AlertTriangle,Check,Clock} from 'lucide-react'
import {dateTime} from './types'
import type {EmailDelivery as Delivery} from './deskTypes'

export default function EmailDelivery({delivery,preview}:{delivery:Delivery|null;preview:boolean}){
 if(!delivery)return null
 const failed=delivery.status==='attempt_failed'
 const accepted=delivery.status==='transport_accepted'
 const Icon=failed?AlertTriangle:accepted?Check:Clock
 return <div className={'message-delivery '+(failed?'delivery-failed':'')}>
  <Icon size={14} aria-hidden="true"/>
  <div><strong>{accepted?'Sent to mail transport':failed?'Send attempt failed':'Delivery unconfirmed'}{preview?' · sample':''}</strong>
   <span>{accepted?'Recipient delivery and read status are unconfirmed.':failed?'Native retries may still occur. Check channel health before sending another message.':'Refresh the conversation to check native status. No provider receipt is available.'}</span>
   {(delivery.updated_at||delivery.attempts!==null)&&<span>{delivery.attempts!==null?`Native attempts: ${delivery.attempts}. `:''}{delivery.updated_at?`Last update ${dateTime(delivery.updated_at)}`:''}</span>}
  </div>
 </div>
}
