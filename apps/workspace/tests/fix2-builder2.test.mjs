import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

const read = (name) => readFile(new URL('../src/' + name, import.meta.url), 'utf8')

test('gallery snapshots files before counting uploads (A2-D-15)', async () => {
  const src = await read('KbGallery.tsx')
  assert.match(src, /const files=list\?Array\.from\(list\):\[\]/)
  assert.match(src, /let uploaded=0/)
  assert.doesNotMatch(src, /\$\{list\.length\} file/)
})

test('attachments tab saves distinctly and explains staging (A2-A-1)', async () => {
  const src = await read('TicketDetailTabs.tsx')
  assert.match(src, /Save attachments as private note/)
  assert.match(src, /not sent with a reply or note from the composer/)
  assert.match(src, /Attachments cannot be added right now/)
  assert.match(src, /Customer can see this file/)
})

test('knowledge self-approve only when no other manager exists (A2-D-2)', async () => {
  const src = await read('Knowledge.tsx')
  assert.match(src, /other_managers_exist===false/)
  assert.match(src, /Another manager must approve your draft/)
  assert.match(src, /Publish for staff only/)
  assert.doesNotMatch(src, />Publish to help center</)
})

test('portal gate offers a guest path and honest email copy (A2-D-10/11)', async () => {
  const portal = await read('CustomerPortal.tsx')
  assert.match(portal, /New support request — no account needed/)
  assert.match(portal, /#portal\?new=1'\?'guest':null/)
  const guest = await read('PortalGuest.tsx')
  assert.match(guest, /no account needed/)
  assert.match(guest, /\/portal\/guest\/tickets/)
  const register = await read('PortalRegister.tsx')
  assert.match(register, /confirmationRequired/)
  assert.match(register, /Email confirmation is not set up yet/)
  const recovery = await read('PortalRecovery.tsx')
  assert.match(recovery, /emailConfigured===false/)
  assert.match(recovery, /cannot be sent yet/)
  const signin = await read('LocalSignIn.tsx')
  assert.match(signin, /emailConfigured===false/)
})
