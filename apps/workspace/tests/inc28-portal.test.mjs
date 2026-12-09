import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const src = await readFile(new URL('../src/inc28Validation.ts', import.meta.url), 'utf8')
const js = ts.transpileModule(src, {compilerOptions: {module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022}}).outputText
const {
 validatePassword,
 validateEmail,
 validateRegistration,
 validateRecovery,
 validateReset,
 portalTokenFromHash,
} = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))

test('password rule needs 10 characters with a letter and a number', () => {
 assert.match(validatePassword('short1'), /at least 10/)
 assert.match(validatePassword('longpassword'), /letter and a number/)
 assert.match(validatePassword('1234567890'), /letter and a number/)
 assert.equal(validatePassword('priyo2026!'), null)
})

test('registration validation reports the first problem only', () => {
 const base = {firstname: 'Test', lastname: 'Customer', email: 'a@example.invalid', password: 'priyo2026!', confirm: 'priyo2026!'}
 assert.equal(validateRegistration(base), null)
 assert.match(validateRegistration({...base, firstname: ' '}), /first and last name/)
 assert.match(validateRegistration({...base, email: 'not-an-email'}), /valid email/)
 assert.match(validateRegistration({...base, confirm: 'different1'}), /do not match/)
 assert.match(validateRegistration({...base, password: 'short1', confirm: 'short1'}), /at least 10/)
})

test('recovery and reset validation', () => {
 assert.equal(validateRecovery('a@example.invalid'), null)
 assert.match(validateRecovery('nope'), /valid email/)
 assert.equal(validateReset({password: 'priyo2026!', confirm: 'priyo2026!'}), null)
 assert.match(validateReset({password: 'priyo2026!', confirm: 'other2026!'}), /do not match/)
})

test('portal token parsing reads verify/reset from the hash and nothing else', () => {
 assert.deepEqual(portalTokenFromHash('#portal?verify=abc123'), {verify: 'abc123', reset: null})
 assert.deepEqual(portalTokenFromHash('#portal?reset=xyz789'), {verify: null, reset: 'xyz789'})
 assert.deepEqual(portalTokenFromHash('#portal'), {verify: null, reset: null})
 assert.deepEqual(portalTokenFromHash(''), {verify: null, reset: null})
})
