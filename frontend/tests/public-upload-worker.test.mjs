import test from 'node:test'
import assert from 'node:assert/strict'
import worker from '../public/_worker.js'

const site = 'https://set-to-social.thrivesolution.ro'
const env = { API_ORIGIN: 'https://set-to-social-api.thrivesolution.ro',
  ORIGIN_CLIENT_ID: 'test-id', ORIGIN_CLIENT_SECRET: 'test-secret' }
const send = (path, method, headers = {}, body) =>
  worker.fetch(new Request(site + path, { method, headers, body }), env)
const clip = '/api/clips/' + 'a'.repeat(32)

test('event and upload start reach the private origin with the Firebase bearer forwarded only to the backend', async (t) => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, opts) => {
    calls.push([new URL(url).pathname, opts.method])
    assert.equal(opts.headers.get('CF-Access-Client-Id'), 'test-id')
    assert.equal(opts.headers.get('CF-Access-Client-Secret'), 'test-secret')
    if (opts.method === 'POST') assert.equal(opts.headers.get('Authorization'), 'Bearer firebase-id-token')
    return Response.json({ ok: true }, { status: opts.method === 'POST' ? 201 : 200 })
  })
  assert.equal((await send('/api/events/UntoldMainStage', 'GET')).status, 200)
  assert.equal((await send('/api/events/UntoldMainStage/clips', 'POST',
    { Origin: site, 'Content-Type': 'application/json', Authorization: 'Bearer firebase-id-token' }, '{"filename":"clip.mp4"}')).status, 201)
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

test('Story invites remain available, but manual Instagram verification is removed', async (t) => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, opts) => {
    calls.push([new URL(url).pathname, opts.method])
    return Response.json({ username: 'storyfan' })
  })
  const paths = ['invite/preview', 'invite/confirm']
    .map(route => '/api/instagram/' + route)
  for (const path of paths) {
    assert.equal((await send(path, 'GET')).status, 404)
    assert.equal((await send(path, 'POST', { Origin: 'https://other.example' }, '{}')).status, 403)
    assert.equal((await send(path, 'POST', { Origin: site }, '{"token":"signed"}')).status, 200)
  }
  for (const route of ['start', 'confirm']) {
    assert.equal((await send('/api/instagram/verification/' + route, 'POST', { Origin: site }, '{}')).status, 404)
  }
  assert.deepEqual(calls, paths.map(path => [path, 'POST']))
})

test('fan video session cookies are scoped to the listing and playable clips', async (t) => {
  const name = '__Secure-ssc_fan_video'
  const value = 'v'.repeat(43)
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, opts) => {
    calls.push([opts.headers.get('Cookie'), opts.headers.get('Authorization'), opts.headers.get('Range')])
    return Response.json({}, { headers: { 'Set-Cookie': name + '=' + value + '; Path=/api; Secure; HttpOnly' } })
  })
  const headers = { Cookie: name + '=' + value + '; unrelated=private', Authorization: 'Bearer firebase-id-token' }
  const listing = await send('/api/events/me/clips?offset=0', 'GET', headers)
  assert.equal(listing.status, 200)
  assert.match(listing.headers.get('Set-Cookie'), /^__Secure-ssc_fan_video=/)
  assert.deepEqual(calls[0], [name + '=' + value, 'Bearer firebase-id-token', null])
  const video = await send(clip + '/preview', 'GET', { Cookie: headers.Cookie, Range: 'bytes=0-31' })
  assert.equal(video.headers.get('Set-Cookie'), null)
  assert.deepEqual(calls[1], [name + '=' + value, null, 'bytes=0-31'])
  await send('/api/events/FestivalMainStage', 'GET', headers)
  assert.equal(calls[2][0], null)
  assert.equal((await send('/api/events/me/clips', 'DELETE', headers)).status, 200)
})
