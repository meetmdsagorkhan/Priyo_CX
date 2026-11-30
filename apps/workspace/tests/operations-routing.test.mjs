import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const source=await readFile(new URL('../src/operationsRouting.ts',import.meta.url),'utf8')
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
const {parseOperationHash,isOpKind,isOperationSubview}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))

test('parseOperationHash handles standard operation queues and M1A subviews',()=>{
 assert.deepEqual(parseOperationHash('#operations/incidents'),{subview:'incidents',recordId:null})
 assert.deepEqual(parseOperationHash('#operations/notifications'),{subview:'notifications',recordId:null})
 assert.deepEqual(parseOperationHash('#operations/sla'),{subview:'sla',recordId:null})
 assert.deepEqual(parseOperationHash('#operations/routing'),{subview:'routing',recordId:null})
 assert.deepEqual(parseOperationHash('#operations/macros'),{subview:'macros',recordId:null})
 assert.deepEqual(parseOperationHash('#operations/community'),{subview:'community',recordId:null})
 assert.deepEqual(parseOperationHash('#community'),{subview:'community',recordId:null})
 assert.deepEqual(parseOperationHash('#community/topic42'),{subview:'community',recordId:'topic42'})
})

test('parseOperationHash preserves notification deep-link kind and record ID instead of falling back to incidents',()=>{
 assert.deepEqual(parseOperationHash('#operations/approvals/abc123?ticket=101'),{subview:'approvals',recordId:'abc123'})
 assert.deepEqual(parseOperationHash('#operations/incidents/inc999'),{subview:'incidents',recordId:'inc999'})
 assert.deepEqual(parseOperationHash('#operations/reviews/rev%201'),{subview:'reviews',recordId:'rev 1'})
})

test('parseOperationHash defaults unknown or empty operation hashes safely to incidents',()=>{
 assert.deepEqual(parseOperationHash('#operations/unknown'),{subview:'incidents',recordId:null})
 assert.deepEqual(parseOperationHash('#operations'),{subview:'incidents',recordId:null})
 assert.deepEqual(parseOperationHash(''),{subview:'incidents',recordId:null})
 assert.equal(isOpKind('approvals'),true)
 assert.equal(isOpKind('sla'),false)
 assert.equal(isOperationSubview('sla'),true)
})
