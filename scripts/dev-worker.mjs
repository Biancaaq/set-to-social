import { start } from './dev-env.mjs'

// No reload on code changes: it could stop a render halfway. Restart npm run dev instead.
start('worker', ['python', '-m', 'app.local_worker'])
