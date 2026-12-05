import {useEffect,useState} from 'react'
import {Smile,Meh,Frown,BarChart3,Clock,Mail,Phone,Globe,MessageCircle} from 'lucide-react'
import {api} from './types'
import {channelLabel,formatMinutes,happinessLabel,happinessTone} from './customerDirectory'

export type CustomerStatsData={
 customer_id:number
 tickets:{all:number;open:number;closed:number;overdue:number}
 happiness:{responses:number;average_rating:number|null;satisfied_percent:number|null;distribution:Record<string,number>}
 traffic:{by_channel:Record<string,number>;tickets_analysed:number;total_tickets:number}
 handling_minutes:{first_response_avg:number|null;first_response_measured:number;response_avg:number|null;response_measured:number;resolution_avg:number|null;resolution_measured:number}
 tickets_analysed:number;total_tickets:number
}

const CHANNEL_ICONS:Record<string,typeof Mail>={email:Mail,phone:Phone,web:Globe,chat:MessageCircle,whatsapp:MessageCircle,facebook:MessageCircle,telegram:MessageCircle,sms:MessageCircle,x:MessageCircle,other:Globe}

export default function CustomerStats({customerId}:{customerId:number}){
 const [stats,setStats]=useState<CustomerStatsData|null>(null)
 const [loading,setLoading]=useState(true)
 const [error,setError]=useState('')
 useEffect(()=>{
  let current=true
  setLoading(true);setError('');setStats(null)
  api<CustomerStatsData>(`/desk/customers/${customerId}/stats`)
   .then(data=>{if(current)setStats(data)})
   .catch(e=>{if(current)setError((e as Error).message)})
   .finally(()=>{if(current)setLoading(false)})
  return ()=>{current=false}
 },[customerId])
 if(loading)return <section className="cx-customer-stats" aria-label="Customer stats"><p role="status">Loading customer stats…</p></section>
 if(error||!stats)return <section className="cx-customer-stats" aria-label="Customer stats"><p className="desk-error" role="alert">Customer stats unavailable: {error||'no data'}</p></section>
 const tone=happinessTone(stats.happiness.average_rating)
 const HappinessIcon=tone==='good'?Smile:tone==='bad'?Frown:Meh
 const trafficTotal=Object.values(stats.traffic.by_channel).reduce((a,b)=>a+b,0)
 const handling=stats.handling_minutes
 return <section className="cx-customer-stats" aria-label="Customer stats">
  <div className="cx-stat-card">
   <h3>Tickets</h3>
   <p className="cx-stat-big">{stats.tickets.all}</p>
   <p>{stats.tickets.open} open · {stats.tickets.closed} resolved{stats.tickets.overdue>0?` · ${stats.tickets.overdue} overdue`:''}</p>
  </div>
  <div className="cx-stat-card">
   <h3>Happiness</h3>
   <p className={'cx-stat-big cx-happiness-'+tone}><HappinessIcon size={18}/> {stats.happiness.average_rating===null?'—':`${stats.happiness.average_rating} / 5`}</p>
   <p>{happinessLabel(stats.happiness.average_rating)}{stats.happiness.responses>0?` · ${stats.happiness.satisfied_percent}% satisfied · ${stats.happiness.responses} rating${stats.happiness.responses===1?'':'s'}`:' · no ratings left yet'}</p>
  </div>
  <div className="cx-stat-card">
   <h3><BarChart3 size={15}/> Where they reach us</h3>
   {trafficTotal===0?<p>No messages measured yet.</p>:<ul className="cx-channel-bars">{Object.entries(stats.traffic.by_channel).sort((a,b)=>b[1]-a[1]).map(([channel,count])=>{
    const Icon=CHANNEL_ICONS[channel]||Globe
    return <li key={channel}><span><Icon size={14}/> {channelLabel(channel)}</span><span className="cx-channel-bar"><span style={{width:`${Math.round(100*count/Math.max(1,trafficTotal))}%`}}/></span><strong>{count}</strong></li>
   })}</ul>}
   <p className="cx-stat-note">Measured from {stats.traffic.tickets_analysed} of {stats.traffic.total_tickets} tickets.</p>
  </div>
  <div className="cx-stat-card">
   <h3><Clock size={15}/> Handling times</h3>
   <dl className="cx-handling">
    <div><dt>First response</dt><dd>{formatMinutes(handling.first_response_avg)}</dd><dd className="cx-measured">{handling.first_response_measured} measured</dd></div>
    <div><dt>Reply between messages</dt><dd>{formatMinutes(handling.response_avg)}</dd><dd className="cx-measured">{handling.response_measured} measured</dd></div>
    <div><dt>Resolution</dt><dd>{formatMinutes(handling.resolution_avg)}</dd><dd className="cx-measured">{handling.resolution_measured} measured</dd></div>
   </dl>
   <p className="cx-stat-note">Averages from the newest {stats.tickets_analysed} tickets with readable messages. Tickets without a reply yet are not counted, not treated as zero.</p>
  </div>
 </section>
}
