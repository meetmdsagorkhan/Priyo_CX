import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const source=await readFile(new URL('../src/deskTypes.ts',import.meta.url),'utf8')
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
const {channelName,deliveryStatusDetail,deliveryStatusLabel}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))

test('unified timeline names every native article type and channel key',()=>{
 assert.equal(channelName('email'),'Email')
 assert.equal(channelName('whatsapp message'),'WhatsApp')
 assert.equal(channelName('whatsapp'),'WhatsApp')
 assert.equal(channelName('facebook direct-message'),'Messenger')
 assert.equal(channelName('messenger'),'Messenger')
 assert.equal(channelName('telegram personal-message'),'Telegram')
 assert.equal(channelName('web'),'Web form')
 assert.equal(channelName('phone'),'Phone')
 assert.equal(channelName('sms'),'SMS')
 assert.equal(channelName('twitter direct-message'),'X direct message')
 assert.equal(channelName('note'),'Private note')
})

test('delivery wording never claims receipt without provider evidence',()=>{
 assert.equal(deliveryStatusLabel('queued'),'Queued')
 assert.equal(deliveryStatusLabel('transport_accepted'),'Sent to mail transport')
 assert.equal(deliveryStatusLabel('unconfirmed'),'Delivery unconfirmed')
 assert.equal(deliveryStatusLabel('unknown'),'Delivery unconfirmed')
 assert.equal(deliveryStatusLabel('attempt_failed'),'Send attempt failed')
 assert.match(deliveryStatusDetail('queued'),/Not yet accepted by the transport/)
 assert.match(deliveryStatusDetail('transport_accepted'),/unconfirmed/)
 assert.match(deliveryStatusDetail('unconfirmed'),/No provider receipt/)
})

test('delivered and read are worded as provider receipts',()=>{
 assert.equal(deliveryStatusLabel('delivered'),'Delivered')
 assert.equal(deliveryStatusLabel('read'),'Read')
 assert.match(deliveryStatusDetail('delivered'),/Provider receipt received/)
 assert.match(deliveryStatusDetail('read'),/read receipt/)
})
