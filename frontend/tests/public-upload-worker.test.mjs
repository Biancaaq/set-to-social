import test from 'node:test'
import assert from 'node:assert/strict'
import worker from '../public/_worker.js'

const site = 'https://set-to-social.thrivesolution.ro'
const env = { API_ORIGIN: 'https://set-to-social-api.thrivesolution.ro',
  ORIGIN_CLIENT_ID: 'test-id', ORIGIN_CLIENT_SECRET: 'test-secret' }
const send = (path, method, headers = {}, body) =>
  worker.fetch(new Request(site + path, { method, headers, body }), env)
const clip = '/api/clips/' + 'a'.repeat(32)

test('event and upload start reach the private origin without visitor login', async (t) => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, opts) => {
    calls.push([new URL(url).pathname, opts.method])
    assert.equal(opts.headers.get('CF-Access-Client-Id'), 'test-id')
    assert.equal(opts.headers.get('CF-Access-Client-Secret'), 'test-secret')
    return Response.json({ ok: true }, { status: opts.method === 'POST' ? 201 : 200 })
  })
  assert.equal((await send('/api/events/UntoldMainStage', 'GET')).status, 200)
  assert.equal((await send('/api/events/UntoldMainStage/clips', 'POST',
    { Origin: site, 'Content-Type': 'application/json' }, '{"filename":"clip.mp4"}')).status, 201)
  assert.deepEqual(calls, [
    ['/api/events/UntoldMainStage', 'GET'],
    ['/api/events/UntoldMainStage/clips', 'POST'],
  ])
})

test('resume and preview still rely on the per-clip backend bearer token', async (t) => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, opts) => {
    calls.push([new URL(url).pathname, opts.method, opts.headers.get('Upload-Offset')])
    return Response.json({}, { status: opts.headers.get('Authorization') === 'Bearer clip-token' ? 200 : 404 })
  })
  assert.equal((await send(clip + '/preview', 'GET')).status, 404)
  assert.equal((await send(clip + '/preview', 'GET', { Authorization: 'Bearer clip-token' })).status, 200)
  assert.equal((await send(clip + '/upload', 'GET', { Authorization: 'Bearer clip-token' })).status, 200)
  assert.equal((await send(clip + '/upload', 'PATCH',
    { Authorization: 'Bearer clip-token', 'Upload-Offset': '0' }, 'test')).status, 200)
  assert.deepEqual(calls.at(-1), [clip + '/upload', 'PATCH', '0'])
})

test('does not open any other endpoints or accept cross-origin requests', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => { throw Error('Must not contact origin') })
  assert.equal((await send('/api/admin', 'GET')).status, 404)
  assert.equal((await send('/api/instagram/invite', 'GET')).status, 403)
  assert.equal((await send('/api/events/UntoldMainStage', 'DELETE')).status, 404)
  assert.equal((await send('/api/events/UntoldMainStage/clips', 'POST',
    { Origin: 'https://elsewhere.test' }, '{}')).status, 403)
})

test('Instagram invite and verification endpoints allow exact same-origin POSTs', async (t) => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, opts) => {
    calls.push([new URL(url).pathname, opts.method])
    return Response.json({ username: 'storyfan' })
  })
  const paths = ['invite/preview', 'invite/confirm', 'verification/start', 'verification/confirm']
    .map(route => '/api/instagram/' + route)
  for (const path of paths) {
    assert.equal((await send(path, 'GET')).status, 404)
    assert.equal((await send(path, 'POST', { Origin: 'https://other.example' }, '{}')).status, 403)
    assert.equal((await send(path, 'POST', { Origin: site }, '{"token":"signed"}')).status, 200)
  }
  assert.deepEqual(calls, paths.map(path => [path, 'POST']))
})
