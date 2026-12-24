import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'
async function load(relative){
 const source=await readFile(new URL(relative,import.meta.url),'utf8')
 const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
 return import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))
}
const {ticketSources,ticketSource,sourceLabel,legacyChatRedirect}=await load('../src/ticketSources.ts')
const {channelName}=await load('../src/deskTypes.ts')

test('live chat is a channel filter of the unified inbox, after Web forms',()=>{
 assert.deepEqual(ticketSources.map(s=>s.key),['email','whatsapp','facebook','messenger','instagram','telegram','line','wechat','wecom','discord','sms','phone','web','widget','chat','x','api'])
 assert.equal(sourceLabel('api'),'API channel')
 assert.equal(channelName('api message'),'API channel')
 assert.equal(ticketSource('chat'),'chat')
 assert.equal(sourceLabel('chat'),'Live chat')
 assert.equal(channelName('chat'),'Live chat')
 assert.equal(ticketSource('bogus'),undefined)
 assert.equal(ticketSource(null),undefined)
})

test('a bookmarked legacy #tickets/chat hash redirects to the unified inbox with the chat filter on',()=>{
 assert.equal(legacyChatRedirect('#tickets/chat'),'#tickets?view=all&source=chat')
 assert.equal(legacyChatRedirect('#tickets/chat?view=all'),'#tickets?view=all&source=chat')
 assert.equal(legacyChatRedirect('#tickets'),null)
 assert.equal(legacyChatRedirect('#tickets?view=all&source=email'),null)
 assert.equal(legacyChatRedirect('#tickets/new'),null)
 assert.equal(legacyChatRedirect('#tickets/chat-history'),null)
})
