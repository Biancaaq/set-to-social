import test from 'node:test'
import assert from 'node:assert/strict'
import { openStaffSession } from '../src/staff/staffSession.ts'

const session = { email: 'crew@example.test', role: 'admin' }
const account = { email: 'Crew@example.test', getIdToken: async () => 'firebase-token' }

test('a same-account valid backend session skips token acquisition and renewal', async () => {
  const result = await openStaffSession({
    ...account, getIdToken: async () => assert.fail('must not fetch a Firebase token'),
  }, Promise.resolve(session), () => assert.fail('must not renew'), new AbortController().signal)
  assert.equal(result, session)
})

test('an expired or different-account session uses the normal Firebase exchange', async () => {
  for (const old of [null, { ...session, email: 'someone-else@example.test' }]) {
    const result = await openStaffSession(account, Promise.resolve(old), async token => {
      assert.equal(token, 'firebase-token')
      return session
    }, new AbortController().signal)
    assert.equal(result, session)
  }
})

test('switching accounts while the cookie is being checked aborts the old exchange', async () => {
  const controller = new AbortController()
  let resolve
  const probe = new Promise(done => { resolve = done })
  const result = openStaffSession(account, probe, () => assert.fail('must not create old session'), controller.signal)
  controller.abort()
  resolve(null)
  await assert.rejects(result, { name: 'AbortError' })
})
