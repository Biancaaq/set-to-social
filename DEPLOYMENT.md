# Deploying Set-to-Social

The existing [Web CI and Cloudflare Pages](.github/workflows/web.yml) workflow checks pull requests and builds the Vite app from `frontend/`. Production deployment runs on `main` only and is disabled until `CLOUDFLARE_PAGES_ENABLED=true`. No manual upload is needed after setup.

## Firebase Google sign-in

1. In Firebase project `set-to-social-35616`, register a Web app and enable **Authentication → Google**.
2. Add `set-to-social.thrivesolution.ro` to **Authentication → Settings → Authorized domains**. For local sign-in add `localhost` if missing.
3. Copy the Web SDK `apiKey` and `appId` into `frontend/.env.local` (see `frontend/.env.example`) and into GitHub Actions repository variables `VITE_FIREBASE_API_KEY` and `VITE_FIREBASE_APP_ID`. Never use a private key, service account, or OAuth client secret in Vite.
4. Sign in as an organizer and sign out. This handles identity only: backend role checks and token verification must be added before protecting organizer data. Fan uploads don't require a Google account.

## Cloudflare Pages

1. Create a Direct Upload Pages project named `set-to-social`, production branch `main`.
2. Set GitHub Actions variable `CLOUDFLARE_ACCOUNT_ID`. A repository admin must create the `cloudflare-production` environment, restrict deployments to the `main` branch, and store `CLOUDFLARE_PAGES_API_TOKEN` there (Pages edit for the intended account only). Do not use a repository-wide deploy secret. Leave `WEB_ROOT` unset for `frontend`, and `WEB_OUTPUT` unset for `dist`.
3. After Firebase is ready, enable `CLOUDFLARE_PAGES_ENABLED=true` and run the workflow on `main`. On success, add `set-to-social.thrivesolution.ro` as a custom domain in Pages and verify HTTPS and login.
4. Pages serves the frontend only. FastAPI must be hosted separately before the production `/api/health` route can work.

For local development run `npm run setup`, then `npm run dev` from the repository root.
