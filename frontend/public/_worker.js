const publicRoutes = new Set([
  'GET /api/health',
  'GET /api/webhooks/instagram',
  'POST /api/webhooks/instagram',
])
// The QR flow is public; FastAPI checks per-clip bearer tokens on resume and preview.
const visitorUploadRoutes = [
  /^(GET|PUT) \/api\/me\/audience-preferences$/,
  /^POST \/api\/instagram\/invite\/(preview|confirm)$/,
  /^(GET|DELETE) \/api\/events\/me\/clips$/,
  /^GET \/api\/events\/[a-zA-Z0-9_-]+\/wrapped$/,
  /^GET \/api\/events\/(?:%23)?[a-zA-Z0-9_-]+$/,
  /^POST \/api\/events\/(?:%23)?[a-zA-Z0-9_-]+\/clips$/,
  /^(GET|PATCH) \/api\/clips\/[a-f0-9]{32}\/upload$/,
  /^GET \/api\/clips\/[a-f0-9]{32}\/preview$/,
  /^GET \/api\/replay\/events$/,
  /^GET \/api\/replay\/events\/(?:%23)?[a-zA-Z0-9_-]+$/,
  /^GET \/api\/replay\/clips\/[a-f0-9]{32}\/video$/,
]
const teamRoutes = [/^GET \/api\/instagram\/invite$/]

// Only transport admin requests. FastAPI checks the session and role on every call.
const backendAdminRoutes = [
  /^(GET|PUT) \/api\/admin\/instagram$/,
  /^POST \/api\/admin\/(session|logout)$/,
  /^GET \/api\/admin\/(overview|events|access)$/,
  /^POST \/api\/admin\/access$/,
  /^GET \/api\/admin\/events\/(?:%23)?[a-zA-Z0-9_-]+$/,
  /^(GET|PUT) \/api\/admin\/events\/[a-zA-Z0-9_-]+\/wrapped$/,
  /^GET \/api\/admin\/renders\/[0-9]+\/(review|video|export)$/,
  /^PUT \/api\/admin\/renders\/[0-9]+\/selection$/,
  /^POST \/api\/admin\/renders\/[0-9]+\/(finish|retry|reopen|cancel|post)$/,
  /^GET \/api\/admin\/clips\/[a-f0-9]{32}\/preview$/,
  // Replay
  /^GET \/api\/admin\/replay\/events\/(?:%23)?[a-zA-Z0-9_-]+$/,
  /^POST \/api\/admin\/replay\/events\/(?:%23)?[a-zA-Z0-9_-]+\/(build|segments)$/,
  /^PUT \/api\/admin\/replay\/events\/(?:%23)?[a-zA-Z0-9_-]+\/published$/,
  /^(PUT|DELETE) \/api\/admin\/replay\/segments\/[0-9]+$/,
  // Sync
  /^GET \/api\/admin\/sync\/events\/(?:%23)?[a-zA-Z0-9_-]+\/(status|results)$/,
  /^POST \/api\/admin\/sync\/events\/(?:%23)?[a-zA-Z0-9_-]+\/run$/,
  /^PUT \/api\/admin\/sync\/clips\/[a-f0-9]{32}\/nudge$/,
  /^GET \/api\/admin\/sync\/clips\/[a-f0-9]{32}\/preview$/,
  /^POST \/api\/admin\/sync\/events\/(?:%23)?[a-zA-Z0-9_-]+\/groups\/[0-9]+\/export$/,
  /^(PUT|DELETE) \/api\/admin\/sync\/events\/(?:%23)?[a-zA-Z0-9_-]+\/reference$/,
]
const organizerCookie = '__Secure-ssc_staff'
const fanVideoCookie = '__Secure-ssc_fan_video'
const fanVideosPath = '/api/events/me/clips'
const fanPreview = /^GET \/api\/clips\/[a-f0-9]{32}\/preview$/

const bytes = value => Uint8Array.from(atob(value.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0))
const decode = value => JSON.parse(new TextDecoder().decode(bytes(value)))

async function isTeam(request, env) {
  const jwt = request.headers.get('Cf-Access-Jwt-Assertion')
  if (!jwt || !env.TEAM_ACCESS_AUD || !/^[a-z0-9-]+$/.test(env.TEAM_ACCESS_NAME || '')) return false
  const issuer = 'https://' + env.TEAM_ACCESS_NAME + '.cloudflareaccess.com'
  try {
    const parts = jwt.split('.')
    if (parts.length !== 3) return false
    const [header, payload, signature] = parts
    const { kid, alg } = decode(header)
    const { iss, aud, exp, nbf, email } = decode(payload)
    const now = Date.now() / 1000
    if (alg !== 'RS256' || !kid || iss !== issuer || !email || !Array.isArray(aud) ||
        !aud.includes(env.TEAM_ACCESS_AUD) || !Number.isFinite(exp) || exp <= now || nbf > now) return false
    const response = await fetch(issuer + '/cdn-cgi/access/certs', { redirect: 'error', cf: { cacheTtl: 300, cacheEverything: true } })
    if (!response.ok) return false
    const jwk = (await response.json()).keys.find(key => key.kid === kid)
    const key = await crypto.subtle.importKey('jwk', jwk, { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['verify'])
    return await crypto.subtle.verify('RSASSA-PKCS1-v1_5', key, bytes(signature), new TextEncoder().encode(header + '.' + payload))
  } catch {
    return false
  }
}

const reject = status => new Response(null, { status, headers: { 'cache-control': 'no-store' } })

export default {
  async fetch(request, env) {
    const url = new URL(request.url)
    const path = url.pathname
    if (path !== '/api' && !path.startsWith('/api/')) return env.ASSETS.fetch(request)
    if (url.origin !== 'https://set-to-social.thrivesolution.ro') return reject(404)
    const route = request.method + ' ' + path
    const backendAdmin = backendAdminRoutes.some(pattern => pattern.test(route)) ||
      (/^PUT \/api\/admin\/events\/[a-zA-Z0-9_-]+$/.test(route) && url.searchParams.get('view') === 'wrapped')
    if (!publicRoutes.has(route)) {
      const visitorUpload = visitorUploadRoutes.some(pattern => pattern.test(route))
      if (!visitorUpload && !backendAdmin && !teamRoutes.some(pattern => pattern.test(route))) return reject(404)
      if (!visitorUpload && !backendAdmin && !await isTeam(request, env)) return reject(403)
      if (request.headers.has('Origin') && request.headers.get('Origin') !== url.origin) return reject(403)
    }
    if (!env.ORIGIN_CLIENT_ID || !env.ORIGIN_CLIENT_SECRET ||
        !/^https:\/\/[a-z0-9-]+\.thrivesolution\.ro$/.test(env.API_ORIGIN) || env.API_ORIGIN === url.origin) return reject(503)
    const headers = new Headers({
      'CF-Access-Client-Id': env.ORIGIN_CLIENT_ID,
      'CF-Access-Client-Secret': env.ORIGIN_CLIENT_SECRET,
    })
    for (const name of ['Content-Type', 'Upload-Offset', 'Authorization', 'Range', 'X-Hub-Signature-256']) {
      if (request.headers.has(name)) headers.set(name, request.headers.get(name))
    }
    if (backendAdmin) {
      const cookie = (request.headers.get('Cookie') || '').split(';')
        .map(part => part.trim()).find(part => /^__Secure-ssc_staff=[a-zA-Z0-9_-]{43}$/.test(part))
      if (cookie) headers.set('Cookie', cookie)
      if (request.headers.has('Origin')) headers.set('Origin', request.headers.get('Origin'))
    }
    const fanVideos = path === fanVideosPath && ['GET', 'DELETE'].includes(request.method)
    if (fanVideos || fanPreview.test(route)) {
      const cookie = (request.headers.get('Cookie') || '').split(';')
        .map(part => part.trim()).find(part => /^__Secure-ssc_fan_video=[a-zA-Z0-9_-]{43}$/.test(part))
      if (cookie) headers.set('Cookie', cookie)
    }
    try {
      const result = await fetch(env.API_ORIGIN + path + url.search, {
        method: request.method, headers, body: request.body, redirect: 'manual', cache: 'no-store',
      })
      if (result.status >= 300 && result.status < 400) return reject(502)
      const out = new Headers({ 'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff' })
      for (const name of ['Content-Type', 'Content-Range', 'Accept-Ranges', 'Upload-Offset', 'Content-Disposition']) {
        if (result.headers.has(name)) out.set(name, result.headers.get(name))
      }
      if (backendAdmin && request.method === 'POST' &&
          (path === '/api/admin/session' || path === '/api/admin/logout')) {
        const cookie = result.headers.get('Set-Cookie')
        if (cookie?.startsWith(organizerCookie + '=')) out.set('Set-Cookie', cookie)
      }
      if (fanVideos) {
        const cookie = result.headers.get('Set-Cookie')
        if (cookie?.startsWith(fanVideoCookie + '=')) out.set('Set-Cookie', cookie)
      }
      return new Response(result.body, { status: result.status, headers: out })
    } catch {
      return reject(502)
    }
  },
}
