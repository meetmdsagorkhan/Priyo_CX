import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'
const source=await readFile(new URL('../src/LiveChatClient.ts',import.meta.url),'utf8')
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
const {LiveChatClient,chatText,chatHtml}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))
function fixture(){
 const sockets=[];const snapshots=[];const acknowledgements=[]
 const client=new LiveChatClient('ws://example.invalid/ws',s=>snapshots.push(s),(id,m)=>acknowledgements.push([id,m]),()=>{const ws={readyState:1,sent:[],send(data){this.sent.push(JSON.parse(data))},close(){this.closed=true}};sockets.push(ws);return ws})
 client.connect();const ws=sockets.at(-1);ws.onopen();const emit=(event,data)=>ws.onmessage({data:JSON.stringify([{event,data}])})
 return{client,ws,emit,snapshots,acknowledgements,sockets}
}
const session={id:1,session_id:'opaque',chat_id:1,user_id:3,state:'running',name:'Visitor',messages:[]}
test('connect authenticates with cookie-native login but never silently goes available',()=>{
 const f=fixture();assert.deepEqual(f.ws.sent.map(r=>r.event),['login','chat_status_agent']);assert.equal(f.client.message('opaque','hello'),false);f.client.disconnect()
})
test('native history restores without replaying writes on reconnect',()=>{
 const f=fixture();f.emit('chat_status_agent',{active:true,active_sessions:[session],waiting_chat_count:2});assert.equal(f.client.snapshot.waiting,2);assert.equal(f.client.message('opaque','hello'),true);f.ws.onclose();assert.equal(f.client.message('opaque','again'),false);f.client.connect();f.sockets.at(-1).onopen();assert.deepEqual(f.sockets.at(-1).sent.map(r=>r.event),['login','chat_status_agent']);f.client.disconnect()
})
test('native repeated article events do not duplicate history and only self acknowledgements confirm send',()=>{
 const f=fixture();f.emit('chat_status_agent',{active:true,active_sessions:[session]});const message={id:14,content:'hello',created_by_id:3,created_at:'2026-11-26T00:00:00Z'};f.emit('chat_session_message',{session_id:'opaque',message});assert.equal(f.acknowledgements.length,0);f.emit('chat_session_message',{session_id:'opaque',message,self_written:true});assert.equal(f.client.snapshot.sessions[0].messages.length,1);assert.equal(f.acknowledgements.length,1);f.client.disconnect()
})
test('closed native session cannot be used to send another reply',()=>{
 const f=fixture();f.emit('chat_status_agent',{active:true,active_sessions:[session]});f.emit('chat_session_closed',{session_id:'opaque'});assert.equal(f.client.message('opaque','hello'),false);f.client.disconnect()
})

test('plain chat text preserves code and Unicode without sending visitor HTML',()=>{
 const text='<script>sample</script> & নমুনা\nsecond line'
 assert.equal(chatHtml(text),'&lt;script&gt;sample&lt;/script&gt; &amp; নমুনা<br>second line')
 assert.equal(chatText(chatHtml(text)),text)
})
