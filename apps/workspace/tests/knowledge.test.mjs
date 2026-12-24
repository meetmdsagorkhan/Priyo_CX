import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const helper = await readFile(new URL('../src/knowledgeDraft.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(helper, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const {parseRelatedIds, draftStatusLabel, isReviewOverdue, isExpired, translationFor} = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

test('related article ids are parsed, deduplicated and sorted', () => {
  assert.deepEqual(parseRelatedIds('11, 12, 11'), [11, 12])
  assert.deepEqual(parseRelatedIds(' 3 ; 2 1 '), [1, 2, 3])
  assert.deepEqual(parseRelatedIds('0, -4, abc, 7'), [7])
  assert.deepEqual(parseRelatedIds(''), [])
})

test('draft status copy never implies publication before it happens', () => {
  assert.equal(draftStatusLabel('draft'), 'Awaiting editorial approval.')
  assert.match(draftStatusLabel('approved'), /ready to publish/)
  assert.match(draftStatusLabel('published'), /Published to the help centre/)
  assert.match(draftStatusLabel('published', 'internal'), /staff only — not in the help centre/)
  assert.match(draftStatusLabel('approved', 'internal'), /publish for staff only/)
  assert.match(draftStatusLabel('revoked'), /no longer visible/)
})

test('review and expiry flags use the calendar date, and never flag revoked drafts', () => {
  assert.equal(isReviewOverdue('2000-01-01', 'approved'), true)
  assert.equal(isReviewOverdue('2999-01-01', 'approved'), false)
  assert.equal(isReviewOverdue('2000-01-01', 'revoked'), false)
  assert.equal(isExpired('2000-01-01', 'published'), true)
  assert.equal(isExpired(null, 'published'), false)
})

test('translations resolve by locale code', () => {
  const translations = [{locale: 'bn', title: 'পেমেন্ট সহায়তা'}, {locale: 'en-us', title: 'Payment help'}]
  assert.equal(translationFor(translations, 'bn')?.title, 'পেমেন্ট সহায়তা')
  assert.equal(translationFor(translations, 'fr'), undefined)
})

test('knowledge screen publishes and revokes through real endpoints, with no dead publish text', async () => {
  const source = await readFile(new URL('../src/Knowledge.tsx', import.meta.url), 'utf8')
  assert.doesNotMatch(source, /not yet implemented/i)
  assert.match(source, /\/drafts\/\$\{draft\.id\}\/publish/)
  assert.match(source, /\/drafts\/\$\{id\}\/revoke/)
  assert.match(source, /Publish to help centre/)
  assert.match(source, /Publish for staff only/)
  assert.match(source, /Revoke article/)
  assert.match(source, /Approve draft/)
  assert.match(source, /Bengali title/)
  assert.match(source, /Review by/)
  assert.match(source, /Expires/)
  assert.match(source, /Related article ids/)
  assert.match(source, /category_id/)
})
