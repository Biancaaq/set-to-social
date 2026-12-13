import { copyFileSync, mkdirSync, readdirSync, readFileSync } from 'node:fs'
import { dirname, extname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { IncomingMessage, ServerResponse } from 'node:http'
import type { Plugin, ResolvedConfig } from 'vite'

const prefix = '/presentation/'
const source = fileURLToPath(new URL('../presentation/', import.meta.url))
const types: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.webp': 'image/webp',
  '.woff2': 'font/woff2',
  '.txt': 'text/plain; charset=utf-8',
}

function files() {
  const assets = readdirSync(resolve(source, 'assets'), { withFileTypes: true })
    .filter(entry => entry.isFile() && Object.hasOwn(types, extname(entry.name)) && extname(entry.name) !== '.html')
    .map(entry => 'assets/' + entry.name)
  return ['index.html', 'stage.css', 'stage.js', ...assets]
}

function canonical(req: IncomingMessage, res: ServerResponse) {
  if (req.method !== 'GET' && req.method !== 'HEAD') return false
  const url = new URL(req.url ?? '/', 'http://localhost')
  if (url.pathname !== '/presentation' && url.pathname !== '/presentation/index.html') return false
  res.writeHead(308, { Location: prefix + url.search }).end()
  return true
}

export function presentation(): Plugin {
  let config: ResolvedConfig
  return {
    name: 'static-presentation',
    configResolved(resolved) { config = resolved },
    configureServer(server) {
      const publicFiles = new Map(files().map(name => [prefix + name, name]))
      publicFiles.set(prefix, 'index.html')
      server.middlewares.use((req, res, next) => {
        if (canonical(req, res)) return
        const url = new URL(req.url ?? '/', 'http://localhost')
        if (!url.pathname.startsWith(prefix)) return next()
        if (req.method !== 'GET' && req.method !== 'HEAD') {
          return res.writeHead(405, { Allow: 'GET, HEAD' }).end()
        }
        const name = publicFiles.get(url.pathname)
        if (!name) return res.writeHead(404).end()
        const body = readFileSync(resolve(source, name))
        res.writeHead(200, {
          'Content-Type': types[extname(name)],
          'Content-Length': body.length,
          'X-Content-Type-Options': 'nosniff',
        }).end(req.method === 'HEAD' ? undefined : body)
      })
    },
    configurePreviewServer(server) {
      server.middlewares.use((req, res, next) => {
        if (!canonical(req, res)) next()
      })
    },
    writeBundle() {
      const dest = resolve(config.root, config.build.outDir, 'presentation')
      for (const name of files()) {
        const path = resolve(dest, name)
        mkdirSync(dirname(path), { recursive: true })
        copyFileSync(resolve(source, name), path)
      }
    },
  }
}
