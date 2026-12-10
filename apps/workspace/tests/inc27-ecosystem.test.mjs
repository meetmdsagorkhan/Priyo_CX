import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'
async function load(relative){
 const source=await readFile(new URL(relative,import.meta.url),'utf8')
 const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
 return import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))
}
const {extensionActionLabel,pricingLabel,installStatusLabel,canInstallHere,filterExtensions,installedFirst,parseAnomalySeries,ziaCapabilityState}=await load('../src/ecosystemHelpers.ts')

test('marketplace action and pricing labels never show a price',()=>{
 assert.equal(extensionActionLabel('install'),'Install')
 assert.equal(extensionActionLabel('buy'),'Buy')
 assert.equal(extensionActionLabel('activate'),'Activate')
 assert.equal(extensionActionLabel('visit'),'Visit site')
 assert.equal(pricingLabel('free'),'Free')
 assert.equal(pricingLabel('paid'),'Paid — price on the provider’s site')
 assert.equal(pricingLabel('included'),'Included with the product')
 assert.equal(pricingLabel('provider'),'Provider pricing — see provider site')
 assert.equal(installStatusLabel('installed'),'Installed')
 assert.equal(installStatusLabel('disabled'),'Disabled')
 assert.equal(installStatusLabel('not_installed'),'Not installed')
})

test('only free installs and activations happen in the registry',()=>{
 assert.equal(canInstallHere('install'),true)
 assert.equal(canInstallHere('activate'),true)
 assert.equal(canInstallHere('buy'),false)
 assert.equal(canInstallHere('visit'),false)
})

test('extension filtering by category and text',()=>{
 const items=[
  {id:'a',name:'Shopify Orders',category:'E-Commerce',action:'install',pricing_model:'free',integration:'shopify',summary:'orders',featured:true,install_status:'not_installed'},
  {id:'b',name:'Stripe 360',category:'Finance',action:'install',pricing_model:'paid',integration:'stripe',summary:'payments',featured:false,install_status:'installed'},
  {id:'c',name:'Shopify',category:'E-Commerce',action:'install',pricing_model:'free',integration:'shopify',summary:'store data',featured:false,install_status:'not_installed'},
 ]
 assert.deepEqual(filterExtensions(items,'','shopify').map(e=>e.id),['a','c'])
 assert.deepEqual(filterExtensions(items,'Finance','').map(e=>e.id),['b'])
 assert.deepEqual(filterExtensions(items,'Finance','shopify'),[])
 assert.deepEqual(filterExtensions(items,'','  ').map(e=>e.id),['a','b','c'])
 assert.deepEqual(installedFirst(items).map(e=>e.id),['b','c','a'])
})

test('anomaly series parses label:count lines and drops bad ones',()=>{
 assert.deepEqual(parseAnomalySeries('2026-12-01:12\n2026-12-02:11\nbad line\n2026-12-03:not-a-number\n2026-12-04:-3\n'),[
  {label:'2026-12-01',count:12},
  {label:'2026-12-02',count:11},
 ])
 assert.deepEqual(parseAnomalySeries(''),[])
})

test('zia capability states read plainly',()=>{
 assert.equal(ziaCapabilityState('available'),'Ready')
 assert.equal(ziaCapabilityState('deferred'),'Deferred')
 assert.equal(ziaCapabilityState('missing'),'Not ready')
})

test('D14 — marketplace cards carry third-party provider attribution', async () => {
  const marketplace = await readFile(new URL('../src/Marketplace.tsx', import.meta.url), 'utf8')
  assert.ok(marketplace.includes('by {e.provider}'), 'card shows "by <provider>" next to the name')
  assert.ok(marketplace.includes('a third-party integration, not a Priyo product'), 'detail names the provider as third-party')
  assert.ok(marketplace.includes('<dt>Provider</dt>'), 'detail has a Provider row when one is set')
})
