// Increment 27: Ecosystem helpers — pure functions for the Marketplace page.
// No network, no side effects; covered by apps/workspace/tests/inc27-ecosystem.test.mjs.
export type ExtensionEntry={id:string;name:string;category:string;action:string;pricing_model:string;integration:string|null;summary:string;featured:boolean;install_status:string;provider:string|null}
export type CategoryEntry={name:string;audit_count:number|null;registry_count:number;blurb:string}
export function extensionActionLabel(action:string):string{
 switch(action){
  case 'install':return 'Add (preview)'
  case 'buy':return 'Buy on provider site'
  case 'activate':return 'Add (preview)'
  case 'visit':return 'Visit site'
  default:return 'Preview'
 }
}
export function pricingLabel(model:string):string{
 switch(model){
  case 'free':return 'Free'
  case 'paid':return 'Paid — price on the provider’s site'
  case 'included':return 'Included with the product'
  case 'provider':return 'Provider pricing — see provider site'
  default:return model
 }
}
export function installStatusLabel(status:string):string{
 switch(status){
  case 'installed':return 'Added (preview)'
  case 'disabled':return 'Turned off'
  default:return 'Not added'
 }
}
export function canInstallHere(action:string):boolean{
 // Only free installs and product activations happen in this registry.
 // Paid and external listings are never installed here — the purchase
 // happens on the provider's site.
 return action==='install'||action==='activate'
}
export function filterExtensions(items:ExtensionEntry[],category:string,query:string):ExtensionEntry[]{
 const needle=query.trim().toLowerCase()
 return items.filter(e=>(!category||e.category===category)&&(!needle||e.name.toLowerCase().includes(needle)||e.summary.toLowerCase().includes(needle)))
}
/* Redesign S12 — no merchandising: installed first, then alphabetical by
   name. The registry still carries a `featured` flag from the audit, but
   nothing in Priyo sorts or badges by it. */
export function installedFirst(items:ExtensionEntry[]):ExtensionEntry[]{
 return [...items].sort((a,b)=>((b.install_status==='installed'?1:0)-(a.install_status==='installed'?1:0))||a.name.localeCompare(b.name))
}
export function parseAnomalySeries(text:string):{label:string;count:number}[]{
 // One "label:count" per line, e.g. "2026-12-01:12".
 return text.split('\n').map(line=>line.trim()).filter(Boolean).map(line=>{
  const idx=line.lastIndexOf(':')
  if(idx<0)return null
  const count=Number(line.slice(idx+1).trim())
  const label=line.slice(0,idx).trim()
  if(!label||!Number.isFinite(count)||count<0)return null
  return {label,count:Math.floor(count)}
 }).filter((row):row is {label:string;count:number}=>row!==null)
}
export function ziaCapabilityState(status:string):string{
 return status==='available'?'Preview ready':status==='deferred'?'Not available yet':'Not ready'
}
