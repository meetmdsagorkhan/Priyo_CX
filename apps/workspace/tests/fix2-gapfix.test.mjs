import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
const read = f => readFile(new URL('../src/'+f, import.meta.url), 'utf8')

test('item 8 residue: anchoring opens ancestor details and out-waits slow sections', async () => {
  const src = await read('SetupHome.tsx')
  // Email/Telegram sit in a closed <details>; phantom geometry must be
  // revealed before measuring, or the landing is invisible.
  assert.match(src, /HTMLDetailsElement && !node\.open\) node\.open = true/)
  // Quiet window + minimum dwell, so one slow fetch cannot end the watch.
  assert.match(src, /stableSince > 2000 && performance\.now\(\) - started > 7000/)
  assert.match(src, /addEventListener\('pointerdown', cancel/)
})

test('R-3: Esc closes the token-revoke confirm', async () => {
  const src = await read('ApiTokens.tsx')
  assert.match(src, /e\.key==='Escape'\)setConfirming\(null\)/)
})

test('R-5: portal stamps carry the Asia/Dhaka label; activity copy matches its labels', async () => {
  const portal = await read('portalI18n.ts')
  assert.match(portal, /\(Asia\/Dhaka\)`/)
  const activities = await read('Activities.tsx')
  assert.ok(!activities.includes('Times are in your local time'))
  assert.match(activities, /Times are in \{getDisplayTimezone\(\)\}/)
})
