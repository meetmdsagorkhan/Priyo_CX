import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'
import {inlineDatetime} from './load-module.mjs'

const helper = await inlineDatetime(await readFile(new URL('../src/chatOps.ts', import.meta.url), 'utf8'))
const js = ts.transpileModule(helper, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const {matchAudience, orderAgents, triggerFires, pickCanned, slashQuery, insertCannedReply, formatTranscript, presenceLabel, isAvailable, bucketViews, pct, galleryTabFor, formatBytes} = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

const src = async (name) => readFile(new URL(`../src/${name}`, import.meta.url), 'utf8')

test('audience rules match page title, referrer and url', () => {
  assert.equal(matchAudience(null, {}), true)
  assert.equal(matchAudience({field: 'page_title', operator: 'is', value: 'Pricing'}, {page_title: 'Pricing'}), true)
  assert.equal(matchAudience({field: 'page_title', operator: 'is', value: 'Pricing'}, {page_title: 'Home'}), false)
  assert.equal(matchAudience({field: 'referrer', operator: 'contains', value: 'google'}, {referrer: 'https://google.example/search'}), true)
  assert.equal(matchAudience({field: 'page_url', operator: 'starts_with', value: 'https://priyo.example/help'}, {page_url: 'https://priyo.example/help/refunds'}), true)
  assert.equal(matchAudience({field: 'country', operator: 'is_not', value: 'BD'}, {country: 'US'}), true)
  assert.equal(matchAudience({field: 'unknown', operator: 'is', value: 'x'}, {}), false)
})

test('routing orders agents by type', () => {
  const agents = [{agent_id: 3, active_chats: 2}, {agent_id: 7, active_chats: 0}, {agent_id: 9, active_chats: 1}]
  assert.deepEqual(orderAgents(agents, 'first_available').map(a => a.agent_id), [3, 7, 9])
  assert.deepEqual(orderAgents(agents, 'least_loaded').map(a => a.agent_id), [7, 9, 3])
  assert.deepEqual(orderAgents(agents, 'one_by_one', 7).map(a => a.agent_id), [9, 3, 7])
  assert.deepEqual(orderAgents(agents, 'one_by_one', 9).map(a => a.agent_id), [3, 7, 9])
  assert.deepEqual(orderAgents(agents, 'simultaneous').map(a => a.agent_id), [3, 7, 9])
})

test('triggers fire only on audience and after the delay', () => {
  const trigger = {enabled: true, audience: {field: 'page_title', operator: 'is', value: 'Pricing'}, delay_seconds: 10}
  assert.equal(triggerFires(trigger, {page_title: 'Pricing'}, 9), false)
  assert.equal(triggerFires(trigger, {page_title: 'Pricing'}, 10), true)
  assert.equal(triggerFires(trigger, {page_title: 'Home'}, 60), false)
  assert.equal(triggerFires({...trigger, enabled: false}, {page_title: 'Pricing'}, 60), false)
})

test('canned replies filter by title and tag, and "/" drives the picker', () => {
  const replies = [
    {id: '1', title: 'New visitor greeting', body: 'Hello!', tags: ['greeting'], enabled: true},
    {id: '2', title: 'Apologies', body: 'Sorry.', tags: [], enabled: true},
    {id: '3', title: 'Old reply', body: 'Old.', tags: [], enabled: false},
  ]
  assert.deepEqual(pickCanned(replies, '').map(r => r.id), ['1', '2'])
  assert.deepEqual(pickCanned(replies, 'greet').map(r => r.id), ['1'])
  assert.deepEqual(pickCanned(replies, 'apol').map(r => r.id), ['2'])
  assert.equal(slashQuery('hello /greet'), 'greet')
  assert.equal(slashQuery('hello /'), '')
  assert.equal(slashQuery('hello there'), null)
  assert.equal(slashQuery('/apol'), 'apol')
  assert.equal(insertCannedReply('hello /greet', 'Hello, welcome!'), 'hello Hello, welcome!')
  assert.equal(insertCannedReply('/apol', 'Sorry about that.'), 'Sorry about that.')
})

test('transcript formatting keeps the full chat in order', () => {
  const session = {id: 'chat-1', visitor_id: 'v-1', created_at: '2026-12-05T02:53:00Z', closed_at: '2026-12-05T02:55:00Z', state: 'closed', messages: [
    {sender: 'visitor', body: 'Hello, I need help.', created_at: '2026-12-05T02:53:00Z'},
    {sender: 'agent', body: 'I can help.', created_at: '2026-12-05T02:54:00Z'},
  ]}
  const text = formatTranscript(session, 'Muse Test')
  assert.match(text, /Live chat transcript/)
  assert.match(text, /Visitor: Muse Test/)
  assert.match(text, /\[2026-12-05T02:53:00Z\] Visitor: Hello, I need help\./)
  assert.match(text, /\[2026-12-05T02:54:00Z\] Agent: I can help\./)
  assert.match(text, /Chat closed: 2026-12-05T02:55:00Z/)
})

test('presence labels are honest and only available counts as available', () => {
  assert.equal(presenceLabel('available'), 'Available for chat')
  assert.equal(presenceLabel('break'), 'On a break')
  assert.equal(isAvailable('available'), true)
  assert.equal(isAvailable('busy'), false)
  assert.equal(isAvailable('offline'), false)
})

test('view buckets split registered from anonymous and pct never returns NaN', () => {
  const events = [
    {created_at: '2026-12-05T10:00:00Z', audience: 'registered'},
    {created_at: '2026-12-05T11:00:00Z', audience: 'anonymous'},
    {created_at: '2026-12-04T10:00:00Z', audience: 'registered'},
    {created_at: '2026-12-03T10:00:00Z', audience: 'registered'},
  ]
  const buckets = bucketViews(events, '2026-12-04T00:00:00Z', '2026-12-05T23:59:59Z')
  assert.deepEqual(buckets.map(b => b.date), ['2026-12-04', '2026-12-05'])
  assert.equal(buckets[1].all, 2)
  assert.equal(buckets[1].registered, 1)
  assert.equal(buckets[1].anonymous, 1)
  assert.equal(pct(1, 2), 50)
  assert.equal(pct(0, 0), null)
  assert.equal(pct(3, 0), null)
})

test('gallery tab detection and byte formatting', () => {
  assert.equal(galleryTabFor('image/png'), 'image')
  assert.equal(galleryTabFor('application/pdf'), 'pdf')
  assert.equal(galleryTabFor('audio/mpeg'), 'audio')
  assert.equal(galleryTabFor('video/mp4'), 'video')
  assert.equal(galleryTabFor('application/x-msdownload'), null)
  assert.equal(formatBytes(500), '500 B')
  assert.equal(formatBytes(2048), '2.0 KB')
  assert.equal(formatBytes(3 * 1024 * 1024), '3.0 MB')
})

test('increment-29 screens exist and wire the right endpoints', async () => {
  const gallery = await src('KbGallery.tsx')
  for (const label of ['All', 'Images', 'PDF', 'Audio', 'Videos', 'New', 'Upload files', 'Favorites']) {
    assert.ok(gallery.includes(label), `KbGallery should show ${label}`)
  }
  assert.match(gallery, /\/desk\/knowledge\/gallery\/items/)
  assert.match(gallery, /\/desk\/knowledge\/gallery\/folders/)
  const insights = await src('KbInsights.tsx')
  for (const label of ['Last 24 hours', 'Last 7 days', 'Last 30 days', 'Last 365 days', 'Custom', 'Keyword search stats', 'Trending articles', 'Article helpfulness', 'Articles to revisit']) {
    assert.ok(insights.includes(label), `KbInsights should show ${label}`)
  }
  assert.match(insights, /\/desk\/knowledge\/insights/)
  const consoleSrc = await src('ChatOperatorConsole.tsx')
  for (const label of ['Active over 5 minutes', 'Monitored', 'Reopened', 'Missed', 'Feedback', 'Operators']) {
    assert.ok(consoleSrc.includes(label), `ChatOperatorConsole should show ${label}`)
  }
  assert.match(consoleSrc, /\/chat\/console/)
  assert.match(consoleSrc, /\/chat\/presence/)
  assert.ok(consoleSrc.includes('<ChatConvertButton'))
  assert.ok(consoleSrc.includes('<ChatCannedPicker'))
  const convert = await src('ChatConvertButton.tsx')
  assert.match(convert, /convert-to-ticket/)
  assert.match(convert, /Convert to ticket/)
  const admin = await src('ChatOpsAdmin.tsx')
  for (const label of ['Departments', 'Canned replies', 'Routing', 'Triggers', 'Visitors', 'Answer Hub', 'Bots']) {
    assert.ok(admin.includes(label), `ChatOpsAdmin should show ${label}`)
  }
  for (const endpoint of ['/chat/departments', '/chat/canned-replies', '/chat/routing-rules', '/chat/triggers', '/chat/visitors', '/chat/answer-hub/faqs', '/chat/answer-hub/articles', '/chat/bots']) {
    assert.ok(admin.includes(endpoint), `ChatOpsAdmin should call ${endpoint}`)
  }
})

test('increment-29 css uses approved tokens only', async () => {
  const css = await src('zoho-inc29.css')
  const tokens = [...css.matchAll(/var\(--(cx-[a-z-]+)\)/g)].map(m => m[1])
  const allowed = new Set()
  for (const name of ['design-tokens.css', 'design-system.css']) {
    const text = await readFile(new URL(`../src/${name}`, import.meta.url), 'utf8')
    for (const m of text.matchAll(/--(cx-[a-z-]+):/g)) allowed.add(m[1])
  }
  for (const token of new Set(tokens)) assert.ok(allowed.has(token), `token --${token} is not an approved token`)
})
