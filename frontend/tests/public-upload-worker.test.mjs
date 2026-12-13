import test from 'node:test'
import assert from 'node:assert/strict'
import worker from '../public/_worker.js'

const site = 'https://set-to-social.thrivesolution.ro'
const env = { API_ORIGIN: 'https://set-to-social-api.thrivesolution.ro',
  ORIGIN_CLIENT_ID: 'test-id', ORIGIN_CLIENT_SECRET: 'test-secret' }
const send = (path, method, headers = {}, body) =>
  worker.fetch(new Request(site + path, { method, headers, body }), env)
const clip = '/api/clips/' + 'a'.repeat(32)

test('Wrapped forwards fan and staff credentials only on their matching routes', async (t) => {
  const authorization = 'Bearer firebase-id-token'
  const staff = '__Secure-ssc_staff=' + 'a'.repeat(43)
  t.mock.method(globalThis, 'fetch', async (url, opts) => {
    const organizer = new URL(url).pathname.startsWith('/api/admin/')
    assert.equal(opts.headers.get('Authorization'), organizer ? null : authorization)
    assert.equal(opts.headers.get('Cookie'), organizer ? staff : null)
    return Response.json({ ok: true })
  })
  assert.equal((await send('/api/events/me/clips?wrapped_event=FestivalMainStage', 'GET',
    { Authorization: authorization, Cookie: staff })).status, 200)
  assert.equal((await send('/api/admin/events/FestivalMainStage?view=wrapped', 'PUT',
    { Origin: site, Cookie: staff, 'Content-Type': 'application/json' }, '{}')).status, 200)
  assert.equal((await send('/api/admin/events/FestivalMainStage', 'PUT')).status, 404)
})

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


test('public replay forwards only the allowlisted reads and strips all cookies', async (t) => {
  const calls = []
  const replayClip = '/api/replay/clips/' + 'a'.repeat(32) + '/video'
  t.mock.method(globalThis, 'fetch', async (url, opts) => {
    assert.equal(opts.headers.get('Cookie'), null)
    calls.push([new URL(url).pathname, opts.headers.get('Range')])
    return Response.json({}, { headers: { 'Set-Cookie': 'backend=private' } })
  })
  const paths = ['/api/replay/events', '/api/replay/events/Festival-Main_1', '/api/replay/events/%23Festival-Main_1', replayClip]
  assert.equal((await send(paths[0], 'GET')).status, 200)
  for (const path of paths.slice(1)) {
    const response = await send(path, 'GET', {
      Cookie: '__Secure-ssc_staff=' + 's'.repeat(43) + '; __Secure-ssc_fan_video=' + 'f'.repeat(43),
      Range: 'bytes=0-31',
    })
    assert.equal(response.status, 200)
    assert.equal(response.headers.get('Set-Cookie'), null)
  }
  assert.deepEqual(calls, paths.map((path, i) => [path, i ? 'bytes=0-31' : null]))
  assert.equal((await send(paths[0], 'POST')).status, 404)
  assert.equal((await send('/api/replay/events/a%2Fb', 'GET')).status, 404)
  assert.equal((await send('/api/replay/clips/not-a-clip/video', 'GET')).status, 404)
  assert.equal((await send(paths[0], 'GET', { Origin: 'https://other.example' })).status, 403)
  assert.equal(calls.length, 4)
})

test('staff Replay and Sync forward only the staff cookie and preserve backend auth decisions', async (t) => {
  const cookie = '__Secure-ssc_staff=' + 's'.repeat(43)
  const incoming = 'unrelated=secret; ' + cookie + '; __Secure-ssc_fan_video=' + 'f'.repeat(43)
  const replay = '/api/admin/replay/events/%23Main-Stage_1'
  const sync = '/api/admin/sync/events/%23Main-Stage_1'
  const syncClip = '/api/admin/sync/clips/' + 'a'.repeat(32)
  const cases = [
    ['GET', replay], ['POST', replay + '/build'], ['POST', replay + '/segments'],
    ['PUT', replay + '/published'], ['PUT', '/api/admin/replay/segments/42'],
    ['DELETE', '/api/admin/replay/segments/42'], ['GET', sync + '/status'], ['GET', sync + '/results'],
    ['POST', sync + '/run'], ['PUT', sync + '/reference'], ['DELETE', sync + '/reference'],
    ['POST', sync + '/groups/1/export'], ['PUT', syncClip + '/nudge'], ['GET', syncClip + '/preview'],
  ]
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, opts) => {
    const value = opts.headers.get('Cookie')
    calls.push([opts.method, new URL(url).pathname, value])
    return Response.json({}, { status: value === cookie ? 200 : 401 })
  })
  for (const [method, path] of cases) {
    assert.equal((await send(path, method)).status, 401)
    assert.equal((await send(path, method, { Cookie: incoming, Origin: site })).status, 200)
  }
  assert.deepEqual(calls, cases.flatMap(([method, path]) => [[method, path, null], [method, path, cookie]]))
  assert.equal((await send(sync + '/run', 'GET')).status, 404)
  assert.equal((await send(replay + '/published', 'POST')).status, 404)
  assert.equal((await send('/api/admin/replay/segments/nope', 'DELETE')).status, 404)
  assert.equal((await send(sync + '/run', 'POST', { Cookie: incoming, Origin: 'https://other.example' })).status, 403)
  assert.equal(calls.length, cases.length * 2)
})

test('fan preferences forward exact authenticated reads and writes without cookies or caching', async t => {
  const path = '/api/me/audience-preferences'
  const headers = { Authorization: 'Bearer fixture', Cookie: '__Secure-ssc_fan_video=' + 'a'.repeat(43) }
  const proxy = t.mock.method(globalThis, 'fetch', async (url, opts) => {
    assert.equal(url, env.API_ORIGIN + path)
    assert.equal(opts.headers.get('Authorization'), headers.Authorization)
    assert.equal(opts.headers.get('Cookie'), null)
    if (opts.method === 'PUT') assert.equal(await new Response(opts.body).text(), '{"marketing_opt_in":false,"age_band":null}')
    return Response.json({ marketing_opt_in: false, age_band: null }, {
      headers: { 'Set-Cookie': 'never=forward; Secure', 'Cache-Control': 'public' },
    })
  })

  for (const [method, body] of [
    ['GET', undefined], ['PUT', '{"marketing_opt_in":false,"age_band":null}'],
  ]) {
    const response = await send(path, method, { ...headers, Origin: site, 'Content-Type': 'application/json' }, body)
    assert.equal(response.status, 200)
    assert.equal(response.headers.get('Set-Cookie'), null)
    assert.equal(response.headers.get('Cache-Control'), 'private, no-store')
  }

  assert.equal((await send(path, 'DELETE', headers)).status, 404)
  assert.equal((await send(path + '/other', 'GET', headers)).status, 404)
  assert.equal((await send(path, 'PUT', { ...headers, Origin: 'https://other.invalid' }, '{}')).status, 403)
  assert.equal(proxy.mock.callCount(), 2)
})
