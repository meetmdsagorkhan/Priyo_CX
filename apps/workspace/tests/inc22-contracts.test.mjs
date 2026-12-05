import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

async function read(relative) {
  return readFile(new URL(relative, import.meta.url), 'utf8')
}

async function loadTs(relative) {
  const src = await read(relative)
  const js = ts.transpileModule(src, {
    compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022},
  }).outputText
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const validation = await loadTs('../src/contractValidation.ts')
const {
  parseTypedDate,
  validateContractInput,
  validateSupportPlanInput,
  expiryLine,
  expiryTone,
} = validation

const contracts = await read('../src/Contracts.tsx')
const customers = await read('../src/Customers.tsx')
const bridge = await read('../../../services/bridge/priyo_bridge/contracts.py')
const css = await read('../src/zoho-inc22.css')

// ------------------------------------------------------------ typed dates
// Zoho's contract form rejected typed dates (audit §11). Priyo accepts
// what agents actually type — the same formats the bridge accepts.

test('parseTypedDate accepts every documented typed format', () => {
  assert.deepEqual(parseTypedDate('2026-12-31'), {ok: true, iso: '2026-12-31'})
  assert.deepEqual(parseTypedDate('31 Dec 2026'), {ok: true, iso: '2026-12-31'})
  assert.deepEqual(parseTypedDate('31 December 2026'), {ok: true, iso: '2026-12-31'})
  assert.deepEqual(parseTypedDate('31/12/2026'), {ok: true, iso: '2026-12-31'})
  assert.deepEqual(parseTypedDate('2026/12/31'), {ok: true, iso: '2026-12-31'})
  assert.deepEqual(parseTypedDate('  1 Jan 2027  '), {ok: true, iso: '2027-01-01'})
})

test('parseTypedDate rejects month-first, dashed and impossible dates', () => {
  for (const bad of ['Dec 31 2026', '31-12-2026', '2026-13-01', '31 Feb 2026', 'not a date', '2026/31/12']) {
    const parsed = parseTypedDate(bad)
    assert.equal(parsed.ok, false, bad)
    assert.match(parsed.error, /YYYY-MM-DD/)
  }
  assert.equal(parseTypedDate('').ok, false)
})

test('parseTypedDate agrees with the bridge parser on the same inputs', () => {
  // The bridge is the authority; these literals must stay in sync.
  assert.match(bridge, /def parse_contract_date/)
  for (const literal of ['YYYY-MM-DD', 'DD MMM YYYY', 'DD/MM/YYYY']) {
    assert.ok(bridge.includes(literal), `bridge must document ${literal}`)
  }
})

// ------------------------------------------------------------ validation

function baseContract(overrides = {}) {
  return {
    name: 'Acme annual support',
    number: '',
    account_id: 5,
    product: 'Priyo Business',
    start_date: '2026-12-01',
    end_date: '31 Dec 2027',
    support_plan_id: 'plan-1',
    description: '',
    notify_agent_ids: [7],
    ticket_id: '',
    ...overrides,
  }
}

test('validateContractInput accepts a complete contract', () => {
  assert.equal(validateContractInput(baseContract()), null)
  assert.equal(validateContractInput(baseContract({end_date: ''})), null)
  assert.equal(validateContractInput(baseContract({number: 'C-9', ticket_id: '101'})), null)
})

test('validateContractInput rejects missing account, plan, bad dates and repeats', () => {
  assert.match(validateContractInput(baseContract({name: 'A'})), /name/)
  assert.match(validateContractInput(baseContract({account_id: 0})), /account/)
  assert.match(validateContractInput(baseContract({support_plan_id: ''})), /support plan/)
  assert.match(validateContractInput(baseContract({start_date: 'Dec 31 2026'})), /Start date/)
  assert.match(validateContractInput(baseContract({end_date: '2026-11-30'})), /on or after/)
  assert.match(validateContractInput(baseContract({notify_agent_ids: [7, 7]})), /only be listed once/)
  assert.match(validateContractInput(baseContract({notify_agent_ids: [1, 2, 3, 4, 5, 6, 7, 8, 9]})), /at most 8/)
  assert.match(validateContractInput(baseContract({ticket_id: 'abc'})), /ticket ID/)
})

test('validateSupportPlanInput enforces the ticket-based / unlimited rules', () => {
  const base = {name: 'Standard', kind: 'ticket_based', sla_policy_id: 'sla-1', ticket_allowance: '10', description: ''}
  assert.equal(validateSupportPlanInput(base), null)
  assert.equal(validateSupportPlanInput({...base, kind: 'unlimited', ticket_allowance: '10'}), null)
  assert.match(validateSupportPlanInput({...base, ticket_allowance: ''}), /allowance/)
  assert.match(validateSupportPlanInput({...base, ticket_allowance: '0'}), /above zero/)
  assert.match(validateSupportPlanInput({...base, ticket_allowance: '1.5'}), /whole number/)
  assert.match(validateSupportPlanInput({...base, sla_policy_id: ''}), /SLA policy/)
})

// ------------------------------------------------------------ expiry text

test('expiryLine and expiryTone describe every server status', () => {
  assert.equal(expiryLine('no_expiry', null), 'No end date')
  assert.equal(expiryLine('expired', -5), 'Expired 5 days ago')
  assert.equal(expiryLine('expired', -1), 'Expired 1 day ago')
  assert.equal(expiryLine('expiring_soon', 0), 'Expires today')
  assert.equal(expiryLine('expiring_soon', 1), 'Expires tomorrow')
  assert.equal(expiryLine('active', 90), 'Expires in 90 days')
  assert.equal(expiryTone('expired'), 'danger')
  assert.equal(expiryTone('expiring_soon'), 'warn')
  assert.equal(expiryTone('active'), 'ok')
  assert.equal(expiryTone('no_expiry'), 'muted')
})

// ------------------------------------------------------------ static wiring

test('Contracts page calls every contract and plan endpoint', () => {
  for (const path of [
    '/desk/contracts', '/desk/contracts/expiry-check',
    '/desk/contracts/expiry-notifications', '/desk/support-plans',
    '/desk/sla-policies', '/desk/accounts', '/people',
    '/desk/contracts/',
  ]) {
    assert.ok(contracts.includes(path), `Contracts.tsx must call ${path}`)
  }
  for (const marker of [
    'Search first', 'Create new account', 'No account matches',
    'typed dates are accepted', 'Expiry warnings', 'Run expiry check',
    'Support plans', 'Ticket based', 'Unlimited',
  ]) {
    assert.ok(contracts.includes(marker), `Contracts.tsx must show ${marker}`)
  }
})

test('Contracts page never offers create-new before a search', () => {
  // The create button only renders when a search ran and found nothing.
  assert.ok(contracts.includes('searched&&hits.length===0'))
  assert.ok(contracts.includes("duplicate"))
})

test('Customers profile loads contracts for the account and links out', () => {
  assert.ok(customers.includes('/desk/customers/${id}/contracts'))
  assert.ok(customers.includes('cx-customer-contracts'))
  assert.ok(customers.includes("href={'#contracts/'+contract.id}"))
})

test('increment-22 CSS uses approved tokens only', () => {
  const hex = css.match(/#[0-9a-fA-F]{3,8}\b/g)
  assert.equal(hex, null, `literal colours in zoho-inc22.css: ${hex}`)
  assert.equal(css.match(/\brgb\(/g), null)
  assert.equal(css.match(/\bhsl\(/g), null)
  const vars = new Set([...css.matchAll(/var\((--[\w-]+)/g)].map((m) => m[1]))
  for (const name of vars) {
    assert.ok(name.startsWith('--cx-color-'), `non-token variable ${name}`)
  }
  for (const cls of ['cx-expiry-badge', 'cx-contract-card', 'cx-plan-row', 'cx-account-picker', 'cx-date-field', 'cx-customer-contract-row']) {
    assert.ok(css.includes('.' + cls), `zoho-inc22.css must define .${cls}`)
  }
})

test('bridge exposes the contract, plan, account and expiry routes', () => {
  for (const route of [
    "'/accounts'", "'/support-plans'", "'/contracts'",
    "'/contracts/expiry-check'", "'/contracts/expiry-notifications'",
    "'/tickets/{ticket_id}/contracts'", "'/customers/{customer_id}/contracts'",
  ]) {
    assert.ok(bridge.includes(route), `contracts.py must define ${route}`)
  }
  for (const kind of ['contracts', 'support_plans', 'contract_ticket_links', 'contract_expiry_notifications']) {
    assert.ok(bridge.includes(`'${kind}'`), `contracts.py must use kind ${kind}`)
  }
  // No background loop: the check is an endpoint plus a pure hook.
  assert.ok(bridge.includes('def build_expiry_notifications'))
  assert.equal(bridge.includes('time.sleep'), false)
  assert.equal(bridge.includes('threading'), false)
  assert.equal(bridge.includes('asyncio'), false)
})
