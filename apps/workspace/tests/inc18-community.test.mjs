import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import ts from 'typescript'

const root = new URL('..', import.meta.url)
const read = (path) => readFile(new URL(path, root), 'utf8')

const helpersSrc = await read('src/communityTypes.ts')
const helpersJs = ts.transpileModule(helpersSrc, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const helpers = await import('data:text/javascript;base64,' + Buffer.from(helpersJs).toString('base64'))
const {
 validateNewTopic, buildNewTopicPayload, emptyNewTopic, splitList,
 validateFeaturedImage, validateTopicFiles, filterCommunityTopics,
 sortCommunityTopics, renderRichPreview, renderTopicBody, isRichHtmlBody,
} = helpers

const base = { ...emptyNewTopic(), title: 'Refund not received', body: 'My refund has not arrived after a week.' }

test('validateNewTopic accepts a complete form and rejects short titles, bad tags and bad emails', () => {
 assert.equal(validateNewTopic(base), null)
 assert.match(validateNewTopic({ ...base, title: 'Hi' }), /at least 4/)
 assert.match(validateNewTopic({ ...base, body: 'short' }), /at least 10/)
 assert.match(validateNewTopic({ ...base, tags: 'a,b,c,d,e,f,g,h,i,j,k' }), /at most 10/)
 assert.match(validateNewTopic({ ...base, tags: 'bad!tag' }), /Tags use/)
 assert.match(validateNewTopic({ ...base, emailTo: 'not-an-email' }), /valid email/)
 assert.match(validateNewTopic({ ...base, emailTo: 'a@x.com,b@x.com,c@x.com,d@x.com,e@x.com,f@x.com' }), /at most 5/)
 assert.match(validateNewTopic({ ...base, seoTitle: 'x'.repeat(71) }), /70 characters/)
})

test('buildNewTopicPayload trims and splits tags and email lists', () => {
 const payload = buildNewTopicPayload({ ...base, tags: ' billing , refund ', emailTo: ' a@priyo.com , b@priyo.com ', seoTitle: ' Refund help ', seoKeywords: 'refund', seoDescription: '', seoUseInTitle: true, follow: true, sticky: true, wantsTicket: true })
 assert.deepEqual(payload.tags, ['billing', 'refund'])
 assert.deepEqual(payload.email_to, ['a@priyo.com', 'b@priyo.com'])
 assert.equal(payload.seo.title_tag, 'Refund help')
 assert.equal(payload.seo.use_in_title, true)
 assert.equal(payload.sticky, true)
 assert.equal(payload.wants_ticket, true)
 assert.deepEqual(splitList(' a , , b '), ['a', 'b'])
})

test('validateFeaturedImage enforces type and 1 MB limit', () => {
 assert.equal(validateFeaturedImage({ type: 'image/png', size: 1024 }), null)
 assert.match(validateFeaturedImage({ type: 'image/webp', size: 1024 }), /JPEG, PNG or GIF/)
 assert.match(validateFeaturedImage({ type: 'image/jpeg', size: 1024 * 1024 + 1 }), /at most 1 MB/)
 assert.match(validateFeaturedImage({ type: 'image/gif', size: 0 }), /nonempty/)
})

test('validateTopicFiles enforces 3 files and 20 MB limits', () => {
 const file = (size) => ({ size })
 assert.equal(validateTopicFiles([file(100), file(200)]), null)
 assert.match(validateTopicFiles([file(1), file(1), file(1), file(1)]), /up to 3/)
 assert.match(validateTopicFiles([file(20 * 1024 * 1024 + 1)]), /at most 20 MB/)
 assert.match(validateTopicFiles([file(15 * 1024 * 1024), file(10 * 1024 * 1024)]), /total at most 20 MB/)
})

const topics = [
 { id: '1', title: 'Refund delay', body: 'refund', category: 'Billing', type: 'question', status: 'open', forum_id: null, tags: ['refund'], sticky: false, views: 5, comments: 1, likes: 2, created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-02T00:00:00Z', last_activity_at: '2026-12-02T00:00:00Z' },
 { id: '2', title: 'Pinned announcement', body: 'hello', category: 'General', type: 'announcement', status: 'open', forum_id: 'f1', tags: [], sticky: true, views: 1, comments: 0, likes: 0, created_at: '2026-12-03T00:00:00Z', updated_at: '2026-12-03T00:00:00Z', last_activity_at: '2026-12-03T00:00:00Z' },
 { id: '3', title: 'How do I reset my password', body: 'password', category: 'Account', type: 'question', status: 'answered', forum_id: null, tags: [], sticky: false, views: 50, comments: 4, likes: 9, created_at: '2026-11-01T00:00:00Z', updated_at: '2026-11-05T00:00:00Z', last_activity_at: '2026-11-05T00:00:00Z' },
]

test('filterCommunityTopics filters by query, type, status and forum', () => {
 assert.deepEqual(filterCommunityTopics(topics, { query: 'refund', type: 'all', status: 'all', forumId: null }).map(t => t.id), ['1'])
 assert.deepEqual(filterCommunityTopics(topics, { query: '', type: 'announcement', status: 'all', forumId: null }).map(t => t.id), ['2'])
 assert.deepEqual(filterCommunityTopics(topics, { query: '', type: 'all', status: 'answered', forumId: null }).map(t => t.id), ['3'])
 assert.deepEqual(filterCommunityTopics(topics, { query: '', type: 'all', status: 'all', forumId: 'f1' }).map(t => t.id), ['2'])
 assert.deepEqual(filterCommunityTopics(topics, { query: 'PASSWORD', type: 'all', status: 'all', forumId: null }).map(t => t.id), ['3'])
})

test('sortCommunityTopics keeps sticky first, then applies the chosen order', () => {
 assert.deepEqual(sortCommunityTopics(topics, 'most_viewed').map(t => t.id), ['2', '3', '1'])
 assert.deepEqual(sortCommunityTopics(topics, 'most_replied').map(t => t.id), ['2', '3', '1'])
 assert.deepEqual(sortCommunityTopics(topics, 'newest').map(t => t.id), ['2', '1', '3'])
 assert.deepEqual(sortCommunityTopics(topics, 'recent').map(t => t.id), ['2', '1', '3'])
})

test('renderTopicBody renders RichEditor HTML through the sanitiser and keeps legacy markup rendering', () => {
 assert.equal(isRichHtmlBody('<p>Hello <strong>world</strong></p>'), true)
 assert.equal(isRichHtmlBody('Hello **bold** text'), false)
 // The sanitiser is supplied by the caller (the shared editor's allowlist);
 // here a passthrough proves the routing, not the sanitiser itself.
 assert.equal(renderTopicBody('<p>Hello</p>', (html) => html), '<p>Hello</p>')
 assert.equal(renderTopicBody('Hello **bold**', (html) => html), '<p>Hello <strong>bold</strong></p>')
 assert.equal(renderRichPreview('plain text'), '<p>plain text</p>')
})

test('renderRichPreview escapes HTML and renders bold, italic, underline and lists', () => {
 const html = renderRichPreview('Hello **bold** and *italic* and __under__\n<script>alert(1)</script>\n- one\n- two\n1. first\n2. second')
 assert.doesNotMatch(html, /<script>/)
 assert.match(html, /&lt;script&gt;/)
 assert.match(html, /<strong>bold<\/strong>/)
 assert.match(html, /<em>italic<\/em>/)
 assert.match(html, /<u>under<\/u>/)
 assert.match(html, /<ul><li>one<\/li><li>two<\/li><\/ul>/)
 assert.match(html, /<ol><li>first<\/li><li>second<\/li><\/ol>/)
 assert.equal(renderRichPreview('plain text'), '<p>plain text</p>')
})

test('changed TS/TSX files parse (transpile only, no execution)', async () => {
 for (const file of ['src/communityTypes.ts', 'src/RichEditor.tsx', 'src/StaffCommunity.tsx', 'src/PortalCommunity.tsx']) {
  const src = await read(file)
  const out = ts.transpileModule(src, {
   compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
   reportDiagnostics: true,
  })
  assert.equal(out.diagnostics?.length ?? 0, 0, `${file} has syntax diagnostics`)
  assert.ok(out.outputText.length > 0)
 }
})

test('community.py exposes the increment-18 routes and keeps detail routes after fixed sub-paths', async () => {
 const src = await read('../../services/bridge/priyo_bridge/community.py')
 for (const route of [
  "'/desk/community/forums'", "'/desk/community/dashboard'", "'/desk/community/recycle-bin'",
  "'/desk/community/{topic_id}'", "'/portal/community/{topic_id}'",
  "'/desk/community/{topic_id}/status'", "'/desk/community/{topic_id}/sticky'",
  "'/desk/community/{topic_id}/featured-image'", "'/desk/community/{topic_id}/attachments'",
  "'/desk/community/topics/{topic_id}/delete-permanently'", "'/desk/community/recycle-bin/empty'",
  "'/desk/community/{topic_id}/escalate'",
 ]) assert.ok(src.includes(route), `missing route ${route}`)
 const detailAt = src.indexOf("'/desk/community/{topic_id}'")
 assert.ok(src.indexOf("'/desk/community/moderation'") < detailAt)
 assert.ok(src.indexOf("'/desk/community/recycle-bin'") < detailAt)
 assert.ok(src.includes('TOPIC_ATTACHMENT_MAX_FILE_BYTES = 20 * 1024 * 1024'))
 assert.ok(src.includes('FEATURED_IMAGE_MAX_BYTES = 1 * 1024 * 1024'))
})

test('zoho-inc18.css uses tokens only, and every cx- class used by the components is defined', async () => {
 const css = await read('src/zoho-inc18.css')
 assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b/)
 const tokens = await read('src/design-tokens.css')
 for (const match of css.matchAll(/var\((--cx-color-[a-z-]+)\)/g)) {
  assert.ok(tokens.includes(match[1] + ':'), `unknown token ${match[1]}`)
 }
 const sharedCss = css + await read('src/ui-wave4.css') + await read('src/zoho-inc19.css')
 const defined = new Set([...sharedCss.matchAll(/\.((?:cx-[a-z0-9-]+))/g)].map(m => m[1]))
 let used = new Set()
 for (const file of ['src/StaffCommunity.tsx', 'src/PortalCommunity.tsx', 'src/RichEditor.tsx']) {
  const src = await read(file)
  // Only className attribute literals carry classes; element ids such as
  // cx-staff-reply are not classes and must not be collected here.
  for (const attr of src.matchAll(/className="([^"]*)"/g)) {
   for (const match of attr[1].matchAll(/cx-[a-z0-9-]+/g)) used.add(match[0])
  }
 }
 for (const name of used) assert.ok(defined.has(name), `class ${name} used but not defined in zoho-inc18.css`)
 for (const name of new Set([...css.matchAll(/\.((?:cx-[a-z0-9-]+))/g)].map(m => m[1]))) assert.ok(used.has(name), `class ${name} defined but unused`)
})

test('new components import only files that exist in the tree', async () => {
 const { access } = await import('node:fs/promises')
 for (const file of ['src/StaffCommunity.tsx', 'src/PortalCommunity.tsx', 'src/RichEditor.tsx']) {
  const src = await read(file)
  for (const match of src.matchAll(/from '\.\/([A-Za-z0-9_.-]+)'/g)) {
   const target = match[1].endsWith('.ts') || match[1].endsWith('.tsx') ? match[1] : match[1] + '.ts'
   const candidates = [`src/${target}`, `src/${match[1]}.tsx`]
   let found = false
   for (const candidate of candidates) {
    try { await access(new URL(candidate, root)); found = true } catch { /* try next */ }
   }
   assert.ok(found, `${file} imports missing ./${match[1]}`)
  }
 }
})
