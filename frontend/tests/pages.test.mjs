import { test } from 'node:test'
import assert from 'node:assert/strict'
import { generateKeyPairSync, sign } from 'node:crypto'
import worker from '../public/_worker.js'
import './public-upload-worker.test.mjs'
import './staff-session.test.mjs'

const site = 'https://set-to-social.thrivesolution.ro'
const env = {
  API_ORIGIN: 'https://origin.thrivesolution.ro',
  ORIGIN_CLIENT_ID: 'test-id', ORIGIN_CLIENT_SECRET: 'test-secret',
  TEAM_ACCESS_NAME: 'demo', TEAM_ACCESS_AUD: 'upload',
}
const call = (path, init = {}, config = env) => worker.fetch(new Request(site + path, init), config)

test('unknown paths, wrong methods, preview domains and missing credentials fail closed', async t => {
  t.mock.method(globalThis, 'fetch', () => assert.fail('unexpected fetch'))
  for (const path of ['/api', '/api/docs', '/api/webhooks/instagram/', '/api/events/x/admin']) {
    assert.equal((await call(path)).status, 404)
  }
  assert.equal((await call('/api/health', { method: 'POST' })).status, 404)
  assert.equal((await worker.fetch(new Request('https://demo.pages.dev/api/health'), env)).status, 404)
  assert.equal((await call('/api/health', {}, {})).status, 503)
  assert.equal((await call('/api/events/demo', {}, {})).status, 503)
  assert.equal((await call('/api/instagram/invite?token=x')).status, 403)
})

test('webhook preserves raw body, query and signature, replaces credentials and blocks redirects', async t => {
  const mock = t.mock.method(globalThis, 'fetch', () => Response.redirect('https://example.com'))
  const res = await call('/api/webhooks/instagram?x=y', { method: 'POST', body: ' raw ', headers: {
    cookie: 'private', 'cf-access-client-secret': 'fake', 'X-Hub-Signature-256': 'signature',
  } })
  assert.equal(res.status, 502)
  const [url, init] = mock.mock.calls[0].arguments
  assert.equal(url, env.API_ORIGIN + '/api/webhooks/instagram?x=y')
  assert.equal(init.redirect, 'manual')
  assert.equal(await new Response(init.body).text(), ' raw ')
  assert.equal(init.headers.get('cookie'), null)
  assert.equal(init.headers.get('cf-access-client-secret'), env.ORIGIN_CLIENT_SECRET)
  assert.equal(init.headers.get('x-hub-signature-256'), 'signature')
})

test('only signed, current team JWTs can forward organizer invite requests', async t => {
  const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 })
  const iss = 'https://demo.cloudflareaccess.com'
  const encode = obj => Buffer.from(JSON.stringify(obj)).toString('base64url')
  const jwt = extra => {
    const data = encode({ kid: 'one', alg: 'RS256' }) + '.' + encode({
      iss, aud: ['upload'], email: 'test@example.org', exp: Date.now()/1000 + 300, ...extra,
    })
    return data + '.' + sign('sha256', Buffer.from(data), privateKey).toString('base64url')
  }
  const mock = t.mock.method(globalThis, 'fetch', url => url.startsWith(iss + '/')
    ? Response.json({ keys: [{ ...publicKey.export({ format: 'jwk' }), kid: 'one' }] })
    : new Response('ok', { headers: { 'set-cookie': 'private' } }))
  const invite = token => call('/api/instagram/invite?token=demo', {
    headers: { 'Cf-Access-Jwt-Assertion': token },
  })
  for (const token of ['bad', jwt({ exp: 1 }), jwt({ aud: ['other'] }), jwt({}).split('.').slice(0,2).join('.') + '.AAAA']) {
    assert.equal((await invite(token)).status, 403)
  }
  const response = await invite(jwt({}))
  assert.equal(response.status, 200)
  assert.equal(response.headers.has('set-cookie'), false)
  const headers = mock.mock.calls.at(-1).arguments[1].headers
  assert.equal(headers.get('authorization'), null)
  assert.equal(headers.get('upload-offset'), null)
  assert.equal(headers.has('Cf-Access-Jwt-Assertion'), false)
})

test('organizer requests pass through to FastAPI without Cloudflare deciding the viewer role', async t => {
  const organizer = '__Secure-ssc_staff=' + 'a'.repeat(43)
  const mock = t.mock.method(globalThis, 'fetch', (url, opts) => {
    if (new URL(url).pathname.endsWith('/session')) {
      assert.equal(opts.headers.get('authorization'), 'Bearer mock-firebase-token')
      assert.equal(opts.headers.get('cookie'), organizer)
      return new Response('{"role":"viewer"}', { headers: {
        'Set-Cookie': organizer + '; Path=/api/admin; HttpOnly; Secure; SameSite=strict',
      } })
    }
    assert.equal(opts.headers.get('authorization'), null)
    assert.equal(opts.headers.get('cookie'), organizer)
    return new Response('', { status: 403 })
  })
  const headers = { Cookie: 'unrelated=value; ' + organizer, Origin: site }
  const session = await call('/api/admin/session', {
    method: 'POST', headers: { ...headers, Authorization: 'Bearer mock-firebase-token' },
  })
  assert.equal(session.status, 200)
  assert.ok(session.headers.get('Set-Cookie')?.startsWith(organizer))
  assert.equal((await call('/api/admin/access', { method: 'POST', headers })).status, 403)
  assert.equal((await call('/api/admin/login', { method: 'POST', headers })).status, 404)
  assert.equal(mock.mock.callCount(), 2)
})

test('GET staff session forwards only its existing cookie and is never publicly cached', async (t) => {
  const organizer = '__Secure-ssc_staff=' + 's'.repeat(43)
  const mock = t.mock.method(globalThis, 'fetch', async (url, opts) => {
    assert.equal(new URL(url).pathname, '/api/admin/session')
    assert.equal(opts.method, 'GET')
    const cookie = opts.headers.get('Cookie')
    assert.ok(cookie === organizer || cookie === null)
    return Response.json({}, { status: cookie ? 200 : 401, headers: { 'Set-Cookie': 'other=ignored' } })
  })
  const warm = await call('/api/admin/session', {
    headers: { Cookie: 'unrelated=secret; ' + organizer },
  })
  assert.equal(warm.status, 200)
  assert.match(warm.headers.get('Cache-Control'), /no-store/)
  assert.equal(warm.headers.get('Set-Cookie'), null)
  assert.equal((await call('/api/admin/session')).status, 401)
  assert.equal((await call('/api/admin/session', { headers: { Origin: 'https://other.example' } })).status, 403)
  assert.equal(mock.mock.callCount(), 2)
})
