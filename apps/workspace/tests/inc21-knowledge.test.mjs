import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile, readdir} from 'node:fs/promises'
import ts from 'typescript'

const helper = await readFile(new URL('../src/knowledgeDraft.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(helper, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const {sanitizeRichHtml, richHtmlToText, isRichHtmlEmpty, parseTags, seoWarnings, helpfulnessPct} = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

const src = async (name) => readFile(new URL(`../src/${name}`, import.meta.url), 'utf8')

test('rich editor output is sanitised to the allowlist', () => {
  assert.equal(sanitizeRichHtml('<p>Hello <script>steal()</script><b>world</b></p>'), '<p>Hello <b>world</b></p>')
  assert.equal(sanitizeRichHtml('<p onclick="bad()">Hi</p>'), '<p>Hi</p>')
  assert.equal(sanitizeRichHtml('<a href="javascript:bad()">click</a>'), '<a href="#">click</a>')
  assert.equal(sanitizeRichHtml('<a href="https://example.invalid/help">help</a>'), '<a href="https://example.invalid/help">help</a>')
  assert.equal(sanitizeRichHtml('<div><h2>Title</h2><ul><li>one</li></ul></div>'), '<div><h2>Title</h2><ul><li>one</li></ul></div>')
  assert.equal(sanitizeRichHtml('<iframe src="https://example.invalid"></iframe><p>kept</p>'), '<p>kept</p>')
  assert.equal(sanitizeRichHtml('<img src="https://example.invalid/a.png" alt="diagram" onerror="bad()">'), '<img src="https://example.invalid/a.png" alt="diagram">')
})

test('rich html reads back as plain text', () => {
  assert.equal(richHtmlToText('<p>Hello<br>world</p>'), 'Hello\nworld')
  assert.equal(richHtmlToText('<h2>Title</h2><p>Fish &amp; chips</p>'), 'Title\nFish & chips')
  assert.equal(richHtmlToText('plain text'), 'plain text')
  assert.equal(isRichHtmlEmpty('<p><br></p>'), true)
  assert.equal(isRichHtmlEmpty('<p> </p>'), true)
  assert.equal(isRichHtmlEmpty('<p>hi</p>'), false)
})

test('tags are parsed, deduplicated and capped', () => {
  assert.deepEqual(parseTags('billing, refund, Billing'), ['billing', 'refund'])
  assert.deepEqual(parseTags('a; b\nc'), ['a', 'b', 'c'])
  assert.deepEqual(parseTags('x'.repeat(41) + ', ok'), ['ok'])
  assert.equal(parseTags('t1,t2,t3,t4,t5,t6,t7,t8,t9,t10,t11').length, 10)
})

test('seo warnings flag missing or overlong fields', () => {
  assert.equal(seoWarnings({}).length, 3)
  assert.equal(seoWarnings({seo_title: 'Short', seo_keywords: 'billing', seo_description: 'One sentence.'}).length, 0)
  assert.match(seoWarnings({seo_title: 'x'.repeat(61), seo_keywords: 'k', seo_description: 'd'}).join(' '), /60 characters/)
  assert.match(seoWarnings({seo_title: 't', seo_keywords: 'k', seo_description: 'x'.repeat(156)}).join(' '), /155 characters/)
})

test('helpfulness is a whole percent, or null with no answers', () => {
  assert.equal(helpfulnessPct(3, 1), 75)
  assert.equal(helpfulnessPct(0, 0), null)
  assert.equal(helpfulnessPct(1, 0), 100)
})

test('knowledge screen has every increment-21 section and reader tab', async () => {
  const source = await src('Knowledge.tsx')
  assert.doesNotMatch(source, /not yet implemented/i)
  for (const label of ['Templates', 'Moderation', 'Recycle bin', 'Dashboard', 'Manage knowledge', 'Guided flows', 'Help widget']) {
    assert.match(source, new RegExp(label.replace(' ', ' ')))
  }
  // Knowledge.tsx renders the section components; the section endpoints live
  // in those components and are covered by the component-endpoint test.
  for (const component of ['<KbTemplates', '<KbModeration', '<KbRecycleBin', '<KbDashboard', '<KbManage', '<GuidedFlows', '<SelfServiceWidget']) {
    assert.ok(source.includes(component), `Knowledge.tsx should render ${component}`)
  }
  for (const endpoint of [
    '/desk/knowledge/articles/${id}/view', '/desk/knowledge/articles/${article.id}/vote',
    '/desk/knowledge/articles/${id}/comments', '/desk/knowledge/articles/${id}/attachments',
    '/desk/knowledge/articles/${id}/feedback', '/desk/knowledge/articles/${id}/history',
    '/desk/knowledge/articles/${id}/insights', '/desk/knowledge/categories',
    '/desk/knowledge/drafts/${id}/approve', '/desk/knowledge/drafts/${draft.id}/publish',
    '/desk/knowledge/drafts/${id}/revoke', '/desk/knowledge/drafts/${id}/recycle',
    '/desk/knowledge/${id}/recycle', '/desk/knowledge/${id}/edit-draft',
  ]) {
    assert.ok(source.includes(endpoint), `Knowledge.tsx should call ${endpoint}`)
  }
  assert.match(source, /Was this article helpful\?/)
  assert.match(source, /RichEditor/)
  assert.match(source, /seo_title/)
  assert.match(source, /add_as_feedback/)
  assert.match(source, /visible_to/)
  assert.match(source, /Move to recycle bin/)
  assert.match(source, /\/drafts\/\$\{draft\.id\}\/publish/)
  assert.match(source, /\/drafts\/\$\{id\}\/revoke/)
  assert.match(source, /\/drafts\/\$\{id\}\/approve/)
  assert.match(source, /Review due/)
  assert.match(source, /Expired/)
})

test('rich editor is a shared dependency-free component', async () => {
  const source = await src('RichEditor.tsx')
  assert.doesNotMatch(source, /not yet implemented/i)
  assert.match(source, /contentEditable/)
  assert.match(source, /execCommand/)
  assert.match(source, /sanitizeRichHtml/)
  for (const label of ['Bold', 'Italic', 'Underline', 'Bullet list', 'Numbered list', 'Add link', 'Add image', 'Insert table', 'Clear formatting', 'Heading 2']) {
    assert.ok(source.includes(label), `RichEditor should offer ${label}`)
  }
  assert.doesNotMatch(source, /from '[^']*\/node_modules|require\(/)
})

test('new knowledge components call their endpoints', async () => {
  const checks = [
    ['KbTemplates.tsx', ['/desk/knowledge/templates', 'Use template', 'Published templates', 'Draft templates']],
    ['KbModeration.tsx', ['/desk/knowledge/moderation', 'Waiting approval', 'Approve', 'Reject']],
    ['KbRecycleBin.tsx', ['/desk/knowledge/recycle', 'Restore', 'Delete permanently', 'Empty recycle bin']],
    ['KbManage.tsx', ['/desk/knowledge/categories', 'Organise categories', '/desk/knowledge/access', 'Disable', 'Enable']],
    ['KbDashboard.tsx', ['/desk/knowledge/dashboard', 'Most viewed articles', 'Views by category', 'Helpfulness']],
    ['GuidedFlows.tsx', ['/desk/knowledge/guided/flows', '/desk/knowledge/guided/templates', 'Use template', 'Try it']],
    ['SelfServiceWidget.tsx', ['/widget/knowledge', 'Answer bot', 'Guided conversation', 'Business messaging', 'Leave a message']],
  ]
  for (const [file, needles] of checks) {
    const source = await src(file)
    assert.doesNotMatch(source, /not yet implemented/i)
    for (const needle of needles) assert.ok(source.includes(needle), `${file} should contain ${needle}`)
  }
})

test('every relative import in the new components resolves', async () => {
  const files = await readdir(new URL('../src/', import.meta.url))
  const components = ['RichEditor.tsx', 'KbTemplates.tsx', 'KbModeration.tsx', 'KbRecycleBin.tsx', 'KbManage.tsx', 'KbDashboard.tsx', 'GuidedFlows.tsx', 'SelfServiceWidget.tsx', 'Knowledge.tsx']
  for (const file of components) {
    const source = await src(file)
    for (const match of source.matchAll(/from '\.\/([A-Za-z0-9_]+)'/g)) {
      const target = `${match[1]}.tsx`
      const alt = `${match[1]}.ts`
      assert.ok(files.includes(target) || files.includes(alt), `${file} imports ./${match[1]} but neither ${target} nor ${alt} exists`)
    }
  }
})

test('increment-21 css uses approved tokens only', async () => {
  const css = await src('zoho-inc21.css')
  assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b/)
  assert.doesNotMatch(css, /rgb\(|hsl\(/)
  assert.match(css, /var\(--cx-/)
  // Consolidation: the inc-21 token fix renamed --cx-border to the
  // defined --cx-color-border (a bare --cx-border is undefined).
  for (const token of ['--cx-ink', '--cx-muted', '--cx-color-border', '--cx-selected', '--cx-primary', '--cx-color-surface']) {
    assert.ok(css.includes(token), `zoho-inc21.css should use ${token}`)
  }
})
