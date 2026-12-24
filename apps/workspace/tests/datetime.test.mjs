// Audit 2 timezone round (A2-A-5/B-2/C-8/D-8/22/24): one timezone path.
// Run under any browser zone (CI uses UTC): display/input are Dhaka by
// default, stored instants are UTC, naive stamps are UTC.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {loadTsModule} from './load-module.mjs'

const dt = await loadTsModule('../src/datetime.ts')
const snooze = await loadTsModule('../src/snooze.ts')

test('Dhaka conversion: 09:00 Dhaka is 03:00 UTC', () => {
  assert.equal(dt.wallInputToIso('2026-12-25T09:00'), '2026-12-25T03:00:00.000Z')
  assert.equal(dt.isoToWallInput('2026-12-25T03:00:00Z'), '2026-12-25T09:00')
  assert.equal(dt.formatDateTime('2026-12-24T03:43:00Z', {labelled: true}),
    '24 Dec 2026, 9:43 am (Asia/Dhaka)')
  assert.equal(dt.formatTime('2026-12-24T04:09:00Z', {labelled: true}),
    '10:09 am (Asia/Dhaka)')
})

test('naive timestamps are UTC, never browser-local', () => {
  assert.equal(dt.parseInstant('2026-12-24T03:43:00').toISOString(),
    '2026-12-24T03:43:00.000Z')
  assert.equal(dt.formatDateTime('2026-12-24T03:43:00', {labelled: true}),
    '24 Dec 2026, 9:43 am (Asia/Dhaka)')
})

test('snooze Tomorrow 9:00 wakes 9:00 Dhaka from a UTC browser (A2-A-5)', () => {
  const now = new Date('2026-12-24T04:00:00Z') // 10:00 Dhaka, Thu
  const [, tomorrow, monday] = snooze.snoozePresets(now)
  assert.equal(tomorrow.at.toISOString(), '2026-12-25T03:00:00.000Z')
  assert.equal(dt.formatDateTime(tomorrow.at), '25 Dec 2026, 9:00 am')
  assert.equal(monday.at.toISOString(), '2026-12-28T03:00:00.000Z') // Mon 9:00 Dhaka
  assert.equal(snooze.toIsoFromLocalInput('2026-12-25T09:00'), '2026-12-25T03:00:00.000Z')
  assert.match(snooze.pendingTimeLabel('2026-12-25T03:00:00Z'),
    /until 25 Dec 2026, 9:00 am \(Asia\/Dhaka\)/)
})

test('plain Pending is not snoozed (A2-A-2)', () => {
  assert.equal(snooze.isSnoozeState('pending'), false)
  assert.equal(snooze.isSnoozeState('pending reminder'), true)
  assert.equal(snooze.isSnoozeState('pending close'), true)
  assert.equal(snooze.isSnoozeState('open'), false)
})

test('activity wall time round-trips in Dhaka (A2-B-2)', async () => {
  const act = await loadTsModule('../src/activityValidation.ts')
  assert.equal(act.toIsoWithOffset('2026-12-25T10:00'), '2026-12-25T04:00:00.000Z')
  assert.equal(act.toLocalInput('2026-12-25T04:00:00Z'), '2026-12-25T10:00')
  assert.equal(dt.formatDateTime(act.toIsoWithOffset('2026-12-25T10:00')),
    '25 Dec 2026, 10:00 am')
})

test('configured user timezone wins; empty/invalid falls back to Dhaka', () => {
  assert.equal(dt.validTimezone(''), 'Asia/Dhaka')
  assert.equal(dt.validTimezone('Not/AZone'), 'Asia/Dhaka')
  assert.equal(dt.wallInputToIso('2026-07-01T09:00', 'Europe/London'),
    '2026-07-01T08:00:00.000Z') // BST = UTC+1
  assert.equal(dt.wallInputToIso('2026-01-01T09:00', 'Europe/London'),
    '2026-01-01T09:00:00.000Z') // GMT
  assert.equal(dt.wallInputToIso('2026-02-31T09:00'), null)
  assert.equal(dt.formatDate('2026-12-24'), '24 Dec 2026')
  assert.equal(dt.formatDateTime('garbage'), '—')
})
