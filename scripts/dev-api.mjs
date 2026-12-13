import { start } from './dev-env.mjs'

start('API', [
  'uvicorn', 'app.local_dev:app', '--host', '127.0.0.1',
  '--port', '8001', '--reload', '--reload-dir', 'app',
])
