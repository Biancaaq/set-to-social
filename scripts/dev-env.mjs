// Starts a backend process for `npm run dev`, with the same isolated environment for each.
import { spawn } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const backend = fileURLToPath(new URL('../backend/', import.meta.url))
const data = fileURLToPath(new URL('../backend/data/dev/', import.meta.url))

// Do not inherit application credentials or a production database path from the shell.
const env = Object.fromEntries(Object.entries(process.env).filter(([name]) =>
  !/^(?:VITE_|INSTAGRAM_|TIKTOK_|SETTOSOCIAL_|FIREBASE_|GOOGLE_APPLICATION_CREDENTIALS$|APP_BASE_URL$|UV_ENV_FILE$|UV_NO_ENV_FILE$|UVICORN_)/i.test(name)
  || /^SETTOSOCIAL_FFMPEG$/i.test(name),
))
env.UV_NO_ENV_FILE = '1'
env.SETTOSOCIAL_DATA_DIR = data
env.SETTOSOCIAL_SITE_ORIGIN = 'http://localhost:5173'
env.APP_BASE_URL = 'http://localhost:5173'

/** `uv run --locked <args>` in backend/. `what` names it if it can't start. */
export function start(what, args) {
  const child = spawn('uv', ['run', '--locked', ...args], { cwd: backend, env, stdio: 'inherit' })
  child.on('error', (error) => {
    console.error(`Could not start the local ${what}: ${error.message}`)
    process.exitCode = 1
  })
  child.on('exit', (code) => {
    process.exitCode = code ?? 1
  })
}
