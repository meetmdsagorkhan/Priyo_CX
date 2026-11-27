import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'
const source=await readFile(new URL('../src/draftText.ts',import.meta.url),'utf8')
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext}}).outputText
const {insertDraftText,restoreDraftMode}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))

test('saved reply insertion preserves surrounding draft and replaces only the selected text',()=>{
 assert.deepEqual(insertDraftText('Hello [name], existing details.','Amina',6,12),{body:'Hello Amina, existing details.',cursor:11})
 assert.deepEqual(insertDraftText('Private context.',' Reply',16,16),{body:'Private context. Reply',cursor:22})
})
test('Bengali and emoji insertion uses browser selection offsets without truncation',()=>{
 const before='ধন্যবাদ 🙂 ';const text='আমরা দেখছি।'
 assert.deepEqual(insertDraftText(before+'More',text,before.length,before.length),{body:before+text+'More',cursor:before.length+text.length})
})
test('saved reply overflow leaves the original draft available for correction',()=>{
 const original='x'.repeat(40000)
 assert.throws(()=>insertDraftText(original,'extra',0,0),/40,000/)
 assert.equal(insertDraftText(original,'y',0,1).body.length,40000)
 assert.equal(original.length,40000)
})

test('internal knowledge can never restore a customer-visible draft mode',()=>{
 for(const mode of [null,'note','email'])for(const hasBody of [false,true])for(const canEmail of [false,true])assert.equal(restoreDraftMode(mode,hasBody,canEmail,true),'note')
})
test('restoration preserves explicit private drafts and defaults older drafts to private',()=>{
 assert.equal(restoreDraftMode('note',true,true,false),'note')
 assert.equal(restoreDraftMode(null,true,true,false),'note')
 assert.equal(restoreDraftMode('email',true,true,false),'email')
 assert.equal(restoreDraftMode(null,false,true,false),'email')
})
