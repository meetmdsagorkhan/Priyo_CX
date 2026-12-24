import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const src = name => readFile(new URL('../src/' + name, import.meta.url), 'utf8')

async function loadTs(name) {
  const source = await src(name)
  const js = ts.transpileModule(source, {
    compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022},
  }).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

test('D54/D43 RichEditor is uncontrolled: typing never re-applies innerHTML', async () => {
  const source = await src('RichEditor.tsx')
  assert.ok(!source.includes('dangerouslySetInnerHTML'),
    'controlled innerHTML resets the caret and reverses typed text')
  assert.match(source, /document\.activeElement!==editor\.current/,
    'outside changes apply only while the editor is not focused')
  assert.match(source, /value!==lastEmitted\.current/,
    'the editor must not re-apply its own emission')
})

test('D54/D43 typing simulation: Bangla + English stays in order', async () => {
  const {sanitizeRichHtml, richHtmlToText} = await loadTs('knowledgeDraft.ts')
  // Model of the fixed contract: the DOM is the source of truth while
  // typing; each keystroke inserts at the caret (end), emits sanitised
  // HTML to the parent, and the parent re-render does not touch the DOM.
  let dom = ''
  let parentValue = ''
  const type = text => {
    for (const ch of text) {
      dom += ch
      parentValue = sanitizeRichHtml(dom)
      // re-render with parentValue: uncontrolled editor leaves dom alone
    }
  }
  type('আমার পেমেন্ট ')
  type('not received')
  type(' — সাহায্য করুন')
  assert.equal(richHtmlToText(parentValue), 'আমার পেমেন্ট not received — সাহায্য করুন')
  // Excerpt display of newly saved content is in the same order.
  assert.ok(richHtmlToText(parentValue).startsWith('আমার পেমেন্ট not'))
})

test('D52 ApiTokens: scopes, expiry, in-app confirm and notice, no window.confirm', async () => {
  const source = await src('ApiTokens.tsx')
  assert.ok(!source.includes('window.confirm'))
  assert.match(source, /Token scope/)
  assert.match(source, /Token expiry/)
  assert.match(source, /role="alertdialog"/)
  assert.match(source, /revoked\. Anything using it has stopped working/)
  assert.match(source, /Read only/)
})

test('D53 Knowledge: category picker only, sole-manager self-approve', async () => {
  const source = await src('Knowledge.tsx')
  assert.ok(!source.includes('Category id (required to publish)'),
    'raw numeric Category ID input must be gone')
  assert.match(source, /bridge_category_id/)
  assert.match(source, /Self-approve \(sole manager\)/)
  assert.match(source, /category_name/)
})

test('D38 MessageBody preserves breaks and tags Bangla; CSS has pre-wrap', async () => {
  const body = await src('MessageBody.tsx')
  assert.match(body, /message-body/)
  assert.match(body, /lang=\{BANGLA\.test\(body\) \? 'bn'/)
  const css = await src('design-system.css')
  assert.match(css, /\.message-body\{white-space:pre-wrap/)
  assert.match(css, /\.message-main>p\{[^}]*white-space:pre-wrap/)
})

test('D50/D51 merge and delete copy matches behaviour', async () => {
  const links = await src('CaseLinks.tsx')
  assert.match(links, /carries the other ticket's whole conversation over/)
  assert.match(links, /messages_carried/)
  const actions = await src('TicketActions.tsx')
  assert.match(actions, /Move to recycle bin/)
  assert.match(actions, /onDeleted/)
  const bin = await src('TicketRecycleBin.tsx')
  assert.match(bin, /ticket-recycle-bin/)
  assert.match(bin, /confirm: true/)
})
