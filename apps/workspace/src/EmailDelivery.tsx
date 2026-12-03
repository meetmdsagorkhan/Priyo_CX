import {AlertTriangle,Check,Clock} from 'lucide-react'
import {dateTime} from './types'
import {deliveryStatusDetail,deliveryStatusLabel} from './deskTypes'
import type {EmailDelivery as Delivery} from './deskTypes'

export default function EmailDelivery({delivery,preview}:{delivery:Delivery|null;preview:boolean}){
 if(!delivery)return null
 const failed=delivery.status==='attempt_failed'||delivery.status==='failed'
 const accepted=delivery.status==='transport_accepted'
 const delivered=delivery.status==='delivered'||delivery.status==='read'
 const Icon=failed?AlertTriangle:delivered||accepted?Check:Clock
 return <div className={'message-delivery '+(failed?'delivery-failed':'')}>
  <Icon size={14} aria-hidden="true"/>
  <div><strong>{deliveryStatusLabel(delivery.status)}{preview?' · sample':''}</strong>
   <span>{deliveryStatusDetail(delivery.status)}</span>
   {(delivery.updated_at||delivery.attempts!==null)&&<span>{delivery.attempts!==null?`Native attempts: ${delivery.attempts}. `:''}{delivery.updated_at?`Last update ${dateTime(delivery.updated_at)}`:''}</span>}
  </div>
 </div>
}
