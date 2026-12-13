# Deploying Set-to-Social

The existing [Web CI and Cloudflare Pages](.github/workflows/web.yml) workflow checks pull requests and builds the Vite app from `frontend/`. Production deployment runs on `ciobdev/set-to-social-deploy` main only and is disabled until `CLOUDFLARE_PAGES_ENABLED=true`. No manual upload is needed after setup.

Production also needs the background worker as a second service: see [Worker_deployment.md](Worker_deployment.md).

## Festival Wrapped

1. In ACRCloud, configure commercial music recognition in a **File Scanning** container for recorded phone audio. If you have soundboard recordings, configure a second container for line-in audio in the same region. Copy the region, container IDs, and a Console API token to the private backend environment using the Wrapped settings in [the environment example](.env.example). Restart the API and background worker. [File Scanning API](https://docs.acrcloud.com/reference/console-api/file-scanning/file-scanning)
2. Pilot on a test event with a known tracklist, a clean recording, and a few representative phone clips. Compare correct and wrong matches, recognition and genre coverage, timestamp accuracy, latency, and cost for each source. Include transitions and crowd noise. Calibrate the score and publication thresholds before turning on Wrapped for a live event.
3. In `/admin`, select the event and set its end time and IANA time zone under **Festival Wrapped**. An empty cutoff defaults to noon the next day in that zone. Set the schedule before the event. If using a clean audio reference, upload it in the Soundboard section and let the worker sync it.
4. Upload as a verified fan, open Wrapped from the upload confirmation or **My videos**, and verify that personal results appear. After the cutoff, check the festival counts against several known contributors and verify that a late upload only changes personal results. Only uploads that received the updated Wrapped consent are eligible.

## Firebase Google sign-in

1. In Firebase project `set-to-social-35616`, register a Web app and enable **Authentication → Google**.
2. Add `set-to-social.thrivesolution.ro` to **Authentication → Settings → Authorized domains**. For local sign-in add `localhost` if missing.
3. Copy the Web SDK `apiKey` and `appId` into the repository-root `.env` for local development (see `.env.example`) and into GitHub Actions repository variables `VITE_FIREBASE_API_KEY` and `VITE_FIREBASE_APP_ID`. Never use a private key, service account, or OAuth client secret in Vite.
4. Sign in as an organizer and sign out. This handles identity only: backend role checks and token verification must be added before protecting organizer data. Fan uploads don't require a Google account.

## Desktop origin and Pages

1. Merge changes into Bianca's repository through review. Keep its Pages publishing disabled. The desktop mirror task fast-forwards the private mirror every two minutes while Robert is signed in. Do not edit mirror main independently. After reboot, verify the task and WSL service after sign-in. Pre-login availability is not assumed.
2. In desktop Ubuntu confirm `curl -fsS http://127.0.0.1:8765/api/health`. Keep SQLite and uploads under `/var/lib/set-to-social`, outside release directories. Back up these files before schema changes. Rolling back a release does not reverse database migrations.
3. Populate the existing private systemd EnvironmentFile with the backend settings from the root `.env.example`, using production values rather than the local defaults. The webhook requires `INSTAGRAM_APP_SECRET`. Restart `set-to-social.service`. Disable request access logs containing verification tokens or invite query strings. Keep one worker for in-memory message deduplication.
4. Run `bash deploy/install-wsl-tunnel.sh` as ciobdev on the desktop only. Enter the dedicated set-to-social-desktop connector token at the hidden prompt. Check `systemctl is-active set-to-social-tunnel` and Cloudflare connection status. No Windows listener or port forwarding is required.
5. Before publishing a tunnel hostname, protect the entire origin hostname with a Cloudflare Access Service Auth policy restricted to a dedicated Pages service token. Route it to `http://127.0.0.1:8765`. Verify direct unauthenticated requests are denied. In Pages production configure `API_ORIGIN` as the HTTPS origin without a trailing slash under thrivesolution.ro. Save `ORIGIN_CLIENT_ID` and `ORIGIN_CLIENT_SECRET` as encrypted server-side bindings.
6. The Pages worker allows health and the exact Instagram webhook path. FastAPI verifies Meta challenges and raw-body signatures. Leave `TEAM_ACCESS_NAME` and `TEAM_ACCESS_AUD` unset to deny uploads and invite lookups. To allow internal testing, protect /e/*, /signup, /api/events/*, /api/clips/* and /api/instagram/* on the custom domain with one team-only Access application. Set those bindings to the team subdomain label and application audience. The worker verifies the signed identity. Firebase sign-in alone never grants API access. Keep uploads private pending mandatory consent, quota and rate controls.
7. In the mirror use repository variables `CLOUDFLARE_ACCOUNT_ID`, `WEB_ROOT=frontend` and the Firebase build variables above. Store a Pages Edit token scoped to the intended account only in the main-only `cloudflare-production` environment as `CLOUDFLARE_PAGES_API_TOKEN`. Enable `CLOUDFLARE_PAGES_ENABLED=true` only after verifying the origin policy and production bindings. Run the workflow on mirror main for project `set-to-social`.
8. Compare /release.txt to mirror main and check that /api/health returns JSON. Verify unauthorized uploads fail, use synthetic footage for a team test, and check signed webhook delivery before changing Meta's callback. Verify one deployment per mirror update and no backend restart on frontend-only changes. For rollback restore the prior Pages deployment and known healthy backend release, preserving persistent data and reviewing schema compatibility.

For local development run `npm run setup`, then `npm run dev` from the repository root. Run `node --test frontend/tests/pages.test.mjs` to exercise the proxy without Cloudflare credentials.

## Organizer access and backend roles

- Visitors can still upload through the existing QR flow without signing in. The separate `/admin` page uses Firebase Google sign-in.
- Signed-in Google accounts can view aggregate activity for open events. Named **User** grants are also read-only; **Admin** grants can read internal footage and staff review data. Only the four configured **Owners** can make rendering changes or grant access. Adding an email grants a role the next time that Google address signs in; this does not send an invitation email.
- In the desktop FastAPI environment set `SETTOSOCIAL_FIREBASE_WEB_API_KEY` to the registered Web SDK API key for `set-to-social-35616`, and `SETTOSOCIAL_OWNER_EMAILS` to the comma-separated, verified Google emails of the four owners. For a non-production development origin, set `SETTOSOCIAL_SITE_ORIGIN` to the exact frontend origin (for example `http://localhost:5173`). Don't commit owner addresses or secrets. The old shared dashboard key is no longer accepted.
- FastAPI validates Google-backed Firebase ID tokens with Firebase, issues a short-lived HttpOnly session cookie, and checks server-side roles on each request. Cloudflare relays the session and requests only; keep machine-to-machine origin Access, and do not add a Cloudflare login for visitors.
- Once reviewed, extend the **existing private-origin tunnel's path allowlist** to include the new `/api/admin/` endpoints while keeping the existing origin service-token policy. Do not remove private-origin protection or add a new gate to the public frontend. This infrastructure change is separate from merging code. No new billing or Firebase Identity Platform upgrade is required for public Google sign-in.
- After rollout, verify anonymous admin access returns 401, a signed-in non-owner can read only aggregate activity, an invited admin cannot mutate or grant access, an owner can grant/update access, and public uploads still work. Do not send live footage to a viewer to test.
