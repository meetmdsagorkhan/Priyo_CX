// Round 2.10 — helpers for the inbox, team and satisfaction reports (pure functions, unit tested).
export type GroupRow={key:string;name:string;tickets:number;open:number;closed:number;avg_first_response_hours:number|null;avg_resolution_hours:number|null;csat_responses:number;csat_average:number|null;kind?:'mail'|'channel'|'other';channel?:string;active?:boolean|null;group_name?:string;members?:number|null}
export type GroupReport={days:number;from:string;to:string;tickets_in_window:number;items:GroupRow[];capped:boolean}
export type RatingGroup={key:string|number|null;name:string;responses:number;average:number|null;satisfied_percent:number|null}
export type RatingComment={ticket_id:number;number:string|null;rating:number;comment:string;agent:string|null;created_at:string}
export type SatisfactionReport={days:number;from:string;to:string;responses:number;average:number|null;satisfied_percent:number|null;distribution:Record<string,number>;by_department:RatingGroup[];by_agent:RatingGroup[];by_channel:RatingGroup[];comments:RatingComment[]}

function cell(value:string|number){const text=String(value);const safe=typeof value==='number'?text:/^\s*[=+\-@＝＋－＠]/.test(text)?"'"+text:text;return '"'+safe.replace(/"/g,'""')+'"'}
const table=(rows:(string|number)[][])=>rows.map(r=>r.map(cell).join(',')).join('\r\n')

export function groupCsv(rows:GroupRow[],mode:'inboxes'|'teams'):string{
 const first=mode==='inboxes'?['Inbox','Channel']:['Team','Department']
 return table([[...first,'Tickets','Open','Closed','Average first response (hours)','Average resolution (hours)','Ratings','Average rating'],
  ...rows.map(r=>[r.name,(mode==='inboxes'?r.channel:r.group_name)||'',r.tickets,r.open,r.closed,r.avg_first_response_hours??'',r.avg_resolution_hours??'',r.csat_responses,r.csat_average??''])])
}

export function satisfactionCsv(report:SatisfactionReport):string{
 const rows:(string|number)[][]=[['Group','Name','Ratings','Average rating','Satisfied (4-5) %']]
 for(const [label,list] of [['Department',report.by_department],['Agent',report.by_agent],['Channel',report.by_channel]] as const)
  for(const g of list)rows.push([label,g.name,g.responses,g.average??'',g.satisfied_percent??''])
 return table(rows)
}

export const ratingText=(average:number|null)=>average===null?'—':`${average.toFixed(1)} / 5`
export const percentText=(value:number|null)=>value===null?'—':`${Math.round(value)}%`
/** Share of each star for the distribution bars; never divides by zero. */
export function distributionShares(distribution:Record<string,number>):{star:number;count:number;share:number}[]{
 const total=Object.values(distribution).reduce((a,b)=>a+b,0)
 return [5,4,3,2,1].map(star=>{const count=distribution[String(star)]||0;return {star,count,share:total?Math.round(count/total*100):0}})
}
