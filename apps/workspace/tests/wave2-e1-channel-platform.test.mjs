import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'

const platform = readFileSync(new URL('../src/ChannelPlatform.tsx', import.meta.url), 'utf8')
const types = readFileSync(new URL('../src/channelPlatformTypes.ts', import.meta.url), 'utf8')
const setup = readFileSync(new URL('../src/SetupChannels.tsx', import.meta.url), 'utf8')

test('platform contract types cover every kind and honest status', () => {
  for (const kind of ['google','microsoft','forwarding','sendgrid','smtp','whatsapp','messenger','instagram'])
    assert.match(types, new RegExp(`'${kind}'`))
  for (const status of ['connected','degraded','disconnected','not_live'])
    assert.match(types, new RegExp(`'${status}'`))
  assert.match(types, /ChannelConnectPanelProps/)
  assert.match(types, /not live|To go live/)
})

test('cards offer test, reconnect, disconnect and plain-language errors', () => {
  assert.match(platform, /Send test message to me/)
  assert.match(platform, /Reconnect/)
  assert.match(platform, /Disconnect/)
  assert.match(platform, /tokens are revoked and webhooks unsubscribed/i)
  assert.match(platform, /Check SPF\/DKIM\/DMARC/)
  assert.match(platform, /ChannelConnectPanels/)
})

test('primary email connect is OAuth or forwarding, never a password form', () => {
  assert.match(platform, /Connect with Google/)
  assert.match(platform, /Connect with Microsoft/)
  assert.match(platform, /Generate forwarding address/)
  assert.match(platform, /Verification ticket/)
  assert.doesNotMatch(platform, /type="password"/)
})

test('manual IMAP form is demoted to Advanced legacy, platform is primary', () => {
  assert.match(setup, /ChannelPlatformSection/)
  assert.match(setup, /Advanced legacy — manual mailboxes/)
  assert.ok(setup.indexOf('<ChannelPlatformSection') < setup.indexOf('<EmailSection'))
})

test('gap-fix F1: dead-letter list with replay button wired to the gateway', () => {
  assert.match(platform, /dead_letters\.map/)
  assert.match(platform, /\/core\/channel-platform\/webhooks\/\$\{letter\.id\}\/replay/)
  assert.match(platform, />Replay<\/button>|Replay<\/button>/)
  assert.match(platform, /dead-letter queue/)
})

test('gap-fix F1: no duplicate panel headings above provider panels', () => {
  assert.doesNotMatch(platform, /<h4>\{panel\.label\}<\/h4>/)
  assert.match(platform, /ChannelConnectPanels\.map\(panel=><panel\.component/)
})

test('gap-fix F1: forwarding not set up names the env var, no fake address', () => {
  assert.match(platform, /BRIDGE_CHANNEL_FORWARDING_DOMAIN/)
  assert.match(platform, /forwarding_configured/)
  assert.match(platform, /disabled=\{busy\|\|!groupId\|\|!state\.forwarding_configured\}/)
  assert.doesNotMatch(platform, /inbound\.example\.invalid/)
})

test('gap-fix F1: google watch not configured is plainly not live', () => {
  assert.match(types, /watch_status === 'not_configured'/)
  assert.match(types, /BRIDGE_GOOGLE_PUBSUB_TOPIC/)
})

test('gap-fix final: failing replay copy matches retry-queue behaviour', () => {
  // A failing replay leaves the dead list while automatic retries run;
  // it only returns below if every retry fails. The copy must say so.
  assert.doesNotMatch(platform, /stays in the queue below/)
  assert.match(platform, /automatic retry queue/)
  assert.match(platform, /return to the list below only if every retry fails/)
})
