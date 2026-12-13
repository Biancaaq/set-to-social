<div align="center">

# SetToSocial

**The crowd films it. You post it tonight.**

SetToSocial turns phone footage from a concert or festival into finished vertical videos the same evening.<br>
It collects clips from fans, syncs them by sound and cuts the best angles on the beat.

[![Open the app](https://img.shields.io/badge/Open_the_app-6C5CE7?style=for-the-badge)](https://set-to-social.thrivesolution.ro)
[![Presentation](https://img.shields.io/badge/Presentation-17161C?style=for-the-badge)](https://set-to-social.thrivesolution.ro/presentation/)
[![PDF](https://img.shields.io/badge/PDF-17161C?style=for-the-badge)](docs/SetToSocial.pdf)

<a href="https://set-to-social.thrivesolution.ro"><img src="docs/images/landing.webp" width="100%" alt="The SetToSocial landing page: The crowd films it. You post it tonight."></a>

</div>

## Presentation

<a href="https://set-to-social.thrivesolution.ro/presentation/"><img src="docs/images/presentation.webp" width="100%" alt="Opening slide of the SetToSocial presentation. Click to open it."></a>

Click the picture to open the interactive deck, or read the [PDF](docs/SetToSocial.pdf). To present offline, open
[`presentation/index.html`](presentation/index.html) from a clone.

## Demo video

<!-- When the demo is on YouTube, replace the line below with this, using the video's ID in both places:
[![Watch the demo](https://img.youtube.com/vi/VIDEO_ID/maxresdefault.jpg)](https://www.youtube.com/watch?v=VIDEO_ID)
-->
*Coming soon on YouTube.*

## How it works

### 1. Fans upload, and get their own Wrapped

Fans scan the event's QR code and send their clips from the browser, with no app to install. Afterwards they get a
shareable recap of their night.

<p align="center">
  <img src="docs/images/upload.webp" width="38%" alt="The fan upload page on a phone">
  &nbsp;&nbsp;
  <img src="docs/images/wrapped.webp" width="38%" alt="A sample Wrapped: 7 clips, 9.4 minutes filmed, 3 songs covered">
</p>

### 2. Clips line up by sound

Clips are placed on one timeline by matching their audio, and any without a confident match are left out. Staff can check
the result and nudge a clip.

<img src="docs/images/sync.webp" width="100%" alt="The Sync timeline, with two phones that filmed the same moment">

### 3. Staff choose the shots

Drafts arrive already cut on the beat. Swipe to keep or reject each shot, or render the suggested picks.

<img src="docs/images/choose.webp" width="100%" alt="The Choose page: a swipeable shot beside the list of slots in the video">

### 4. The video is ready to post

Preview it as it will look in the feed, then download it, post it, or export the project to keep editing.

<img src="docs/images/video.webp" width="100%" alt="The Video page: a finished vertical video in a phone preview">

### 5. Relive the concert

Jump to any song and switch between the phones that filmed it.

<img src="docs/images/replay.webp" width="100%" alt="Concert replay in a 3D Stade de France, with numbered dots for each camera">

---

# Development

FastAPI backend (managed by [uv](https://docs.astral.sh/uv/)) and a React + TypeScript + Vite frontend.
More detail: [product spec](docs/SPEC.md), [edit pipeline](docs/EDIT_PIPELINE.md), [deployment](DEPLOYMENT.md),
[background worker](Worker_deployment.md).

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/) (it downloads the right Python for you)
- [Node.js](https://nodejs.org/) 22 LTS (20.19+ or 22.12+ also work), which includes npm
- Git

## Run locally on Windows

Open PowerShell in the project folder (the one containing `package.json`). If you have not cloned it yet:

```powershell
git clone https://github.com/Biancaaq/set-to-social.git
cd set-to-social
```

Install dependencies on first setup, or after the lockfiles change:

```powershell
npm run setup
```

Once setup succeeds, start the frontend, the API and the background worker together:

```powershell
npm run dev
```

Local dev does not read `.env` or require Firebase or Meta credentials. Public pages, fan uploads,
and the isolated staff pipeline stay available. The local app uses a sample staff identity on a
loopback-only backend, not real Google sessions or production data. My videos, Access,
Submissions and signed Instagram invitations still require the configured live services.
Production always enforces Google authentication and staff roles.

- App: http://localhost:5173
- Fan upload: http://localhost:5173/e/FestivalMainStage
- API docs: http://127.0.0.1:8001/docs

Both servers bind to loopback. The worker (`python -m app.worker`, the `worker` lines in the
terminal) does everything slow: compressing uploads, syncing, preparing drafts and rendering. It
does not reload when the code changes, so restart `npm run dev` after changing what it runs.
Only one worker runs per data folder, and restarting the API doesn't interrupt it. Local SQLite and uploads live in the git-ignored `backend/data/dev/`.
A fresh database starts with the `#FestivalMainStage` event. Local development uses a separate
loopback-only entry point and skips email confirmation; production always requires it. Production
runs the worker as its own service, see [Worker_deployment.md](Worker_deployment.md).

### Fan email verification in production

On the Firebase project, keep Google sign-in enabled and enable **Email/Password → Email link
(passwordless sign-in)** to accept non-Google addresses. Keep the public site's hostname in
**Authentication → Settings → Authorized domains**. Use the existing Firebase Web API key on
both the frontend and backend. Staff authentication remains Google-only.

The upload page stays public, but only a verified Firebase email can start an upload. Fans who
arrive directly type their Instagram username; signed Story invitations still prefill it.
There is no code to send to the Instagram page. Once a fan's whole batch is sent, the upload page
offers **My videos** and opens it automatically unless the fan chooses to stay. **My videos** lists
and plays clips associated with the signed-in Firebase account. Legacy uploads without a verified
owner are not assigned by username or by previously typed email.

The separate Staff page **All uploads** (`/staff/uploads`) lists clips across events and
links back into Alex's event upload pipeline. The backend verifies the organizer session and
role before listing clips or serving playback.

Production keeps its current settings and Firebase project. Vite builds still accept `VITE_*` settings from the root environment; never put secrets in variables with that prefix.

Each upload gets a compressed copy (540p, 30 fps, about 1 Mbit/s) made with
[ffmpeg](https://ffmpeg.org/download.html) by the background worker. Put
`ffmpeg` on your PATH, or set `SETTOSOCIAL_FFMPEG` to its full path. Without it, uploads
still work, and their copies are made once ffmpeg is there.

### Instagram and TikTok setup

This needs a deployed site with HTTPS; `npm run dev` doesn't load these credentials. Instagram is
set up on [Meta for Developers](https://developers.facebook.com/), TikTok on
[TikTok for Developers](https://developers.tiktok.com/). The variables are listed in
[`.env.example`](.env.example) and belong in the backend's private environment file.

#### Instagram Story tag to upload link

```mermaid
sequenceDiagram
    actor Fan
    participant IG as Instagram (Meta)
    participant API as SetToSocial API
    participant Web as Upload page

    Fan->>IG: Posts a Story that mentions the event account
    IG->>API: POST /api/webhooks/instagram (signed with the app secret)
    API->>IG: GET /{IGSID}?fields=username
    API->>IG: POST /{account id}/messages (DM with a signed link)
    IG->>Fan: Direct message
    Fan->>Web: Opens /signup?ig_token=...
    Web->>API: POST /api/instagram/invite/preview
    API-->>Web: Username, shown as verified
    Fan->>Web: Verifies their email, accepts the terms, taps Upload
    Web->>API: POST /api/instagram/invite/confirm
    Web->>API: POST /api/events/{hashtag}/clips (with the token)
```

The fan never logs in to Instagram or grants the app anything. The link proves which account
mentioned the event, and the email verification above is still required.

1. **Accounts.** Use an Instagram professional (Business or Creator) account linked to a Facebook
   Page. In Instagram's message settings, under **Connected tools**, allow access to messages.
2. **App.** In the Meta app dashboard, create a Business app, add the Instagram product (API
   setup with Facebook Login) and Webhooks.
3. **Permissions.** Grant `instagram_basic`, `instagram_manage_messages`,
   `pages_manage_metadata`, `pages_show_list` and `pages_read_engagement`. For posting finished
   videos, add `instagram_content_publish`.
4. **Token and ids.** Set:

   | Variable | Value |
   | --- | --- |
   | `INSTAGRAM_APP_SECRET` | App settings → Basic → App secret |
   | `INSTAGRAM_ACCESS_TOKEN` | Long-lived Page access token with the permissions above |
   | `INSTAGRAM_ACCOUNT_ID` | Id of the Instagram professional account |
   | `INSTAGRAM_WEBHOOK_VERIFY_TOKEN` | A random string you choose |
   | `INSTAGRAM_INVITE_SECRET` | A different long random string; it signs the links |
   | `APP_BASE_URL` | The public site, e.g. `https://set-to-social.thrivesolution.ro` |

   `INSTAGRAM_GRAPH_API_VERSION`, `INSTAGRAM_INVITE_PATH` and `INSTAGRAM_INVITE_TTL_SECONDS`
   (24 hours) have defaults.
5. **Webhook.** Restart the API, then set the callback URL to
   `<APP_BASE_URL>/api/webhooks/instagram` with the same verify token, and subscribe to the
   `messages` field. Also subscribe the app to the linked Page (`/{page-id}/subscribed_apps`).
6. **Go live.** Publish the app. Until Meta's App Review grants advanced access, only accounts with
   a role on the app can be used for testing.

To check it, mention the account in a Story from a test account: the DM should arrive with the
link, and the account appears on **Submissions** (`/staff/submissions`), where the owner can also
change the reply text.

- Anyone who has a link can use it until it expires, so don't share real ones in screenshots or
  videos, and turn off access logs that record invite query strings.
- Duplicate webhooks are filtered in memory, so run a single API worker.

#### TikTok (posting finished videos)

There is **no TikTok Story tag flow**: fans give an Instagram username or use the Instagram link.
TikTok is only connected to the organizer's account, to send a finished video to its inbox.

1. Create an app on TikTok for Developers, add **Login Kit** and the **Content Posting API**,
   request the `video.upload` scope and register a redirect URI.
2. Authorize the organizer's account once, by hand (the app has no callback for this). Open:

   ```
   https://www.tiktok.com/v2/auth/authorize/?client_key=<CLIENT_KEY>&scope=video.upload&response_type=code&redirect_uri=<REDIRECT_URI>&state=<RANDOM>
   ```

3. Check that `state` came back unchanged, then exchange the `code` from the redirect (URL-decoded)
   for tokens: `POST https://open.tiktokapis.com/v2/oauth/token/`, form-encoded, with
   `client_key`, `client_secret`, `code`, `grant_type=authorization_code` and the same
   `redirect_uri`.
4. Set `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` and `TIKTOK_REFRESH_TOKEN`. The backend gets
   access tokens from the refresh token and keeps any replacement in its data folder.

Staff then post a finished video from the app. The caption, visibility and final **Post** happen in
the TikTok app; publishing directly needs TikTok to audit the app. Instagram videos are published
as Reels, not Stories.

### Staff pipeline

Open [Local staff](http://localhost:5173/staff) after `npm run dev` and upload at least two test
clips that filmed the same moment. The only things to do are choosing segments and rendering:

1. Once no clip is still arriving, the worker syncs the clips and prepares up to 3 **drafts**, each
   from a different moment, with up to 3 cameras for each slot (a stretch between two cuts) and a
   suggested pick.
2. On **Choose**, change a draft's picks, or don't, and press **Render**.
3. **Video** shows the renders in progress and every finished video.

On the local app each clip counts as its own camera, so one person can try it all. In production a
video needs clips from at least two different people.

Sync runs on its own; **Sync timeline** shows the result, where staff can nudge a clip or add a
soundboard recording. Both prepare the drafts again, as new clips do. Preparing again replaces only
drafts nobody has touched: drafts with choices and finished videos stay, and a discarded draft comes
back only when the footage or the sync inputs change. A preparation that failed says why on the
dashboard and isn't repeated until one of those changes.

For production, the Sync timeline needs the existing protected API tunnel's path allowlist
to include `/api/admin/sync/` for the event and clip paths above. The worker only forwards the
specific supported methods, and the backend still requires an authorized staff session.

### Admin dashboard

The configured live `/admin` dashboard requires organizer sign-in and the appropriate staff
role. It shows uploaded clips, drafts and videos.

Each clip is placed on the music's timeline by matching its sound to the longest clip's, or to the
soundboard recording when there is one (`backend/app/pipeline/sync.py`, which uses
`backend/app/sync`). A clip that can't be matched with confidence, or drifts too far, is left out
of the video instead of being guessed.

#### Concert replay

`/events` lists the concerts whose replay staff has published; a concert opens on its first
song, with the lineup (artist, then songs) under the picture and a **Change POV** button
that moves to another phone filming the same moment without restarting the song
(`backend/app/replay`, `frontend/src/replay`). Footage is public only after staff presses
Publish in the Replay tab.

- **What is "the same concert":** the event whose upload link the clip came through.
  Sync then groups clips of the same song by their sound. A clip no other clip matches is
  still played, as a song with one camera.
- **Naming songs** needs an ACRCloud project (`SETTOSOCIAL_ACRCLOUD_HOST`, `_ACCESS_KEY`,
  `_ACCESS_SECRET`; use "Recorded Audio" and the Audio Fingerprinting engine). A few
  seconds of audio go to ACRCloud per lookup. Without it, staff types the lineup in the
  Replay tab. What staff types is never replaced.
- **It updates itself:** the worker (`python -m app.worker`) names the songs of an event
  after its sync, as its third automatic step, and again when staff hides or shows a clip.
  Footage that already has songs is not sent to ACRCloud again. The worker is what reads
  the `SETTOSOCIAL_ACRCLOUD_*` variables.
- **From a terminal:** `uv run --directory backend python -m app.replay.run <hashtag>
  --data-dir data [--skip-sync] [--only CLIP ...] [--hide CLIP ...] [--unhide CLIP ...]
  [--publish]` does the same, and `--hide` keeps clips out of the replay.
- **Upload links:** the site's "Upload clips" buttons lead to `VITE_UPLOAD_EVENT` (the
  live event's hashtag, set when building the site), else to the demo event.

#### Choosing the segments

A draft can be changed in two ways, and you can switch between them while choosing:

- **Pick from a list**: every slot with its segments as small looping previews. Choose one per
  slot, or reject the ones you don't want.
- **Swipe**: one short segment at a time, playing, as a stack of cards. Swipe or drag right (or the
  Keep button, or the right arrow key) to keep it for its slot, left (Reject, left arrow) to reject
  it. Backspace or Z undoes the last choice. A bar shows how many of the video's slots are chosen. A
  kept segment skips the slot's other segments, and the last option left for a slot can't be
  rejected.

Every decision is saved at once, so reloading the page keeps them. **Render** queues the video:

- Only one segment can be kept for a slot (choosing another one replaces it).
- A slot you leave open gets the best segment you haven't rejected (the suggested pick if allowed),
  so rendering an untouched draft uses the suggested picks. The page says which slots will be filled
  that way.
- A slot whose segments were all rejected can't be made: take one rejection back.
- Cuts stay on the music's beats, whatever you choose. If neighboring slots end up on the same
  camera they become one shot (except at a drop).
- Several videos can be queued, and another draft changed while one renders.
- **Change the picks** on a finished video makes a new draft with the same choices; the video stays.
- If making a video fails, **Choose again** turns it back into a draft with your decisions kept.

The page should show `API: ok`. Stop everything with Ctrl+C.

## Commands (from the repo root)

| Command | What it does |
| --- | --- |
| `npm run setup` | Install exactly what the lockfiles say. Re-run after pulling dependency changes. |
| `npm run dev` | Run API, web and worker (API and web with hot reload) |
| `npm run dev:api` / `npm run dev:web` / `npm run dev:worker` | Run just one of them |
| `npm run check` | Lint, format check, tests and frontend build. Run before pushing. |

## Adding dependencies

```sh
uv add --directory backend <package>
npm --prefix frontend install <package>
```

Commit the changed manifest **and** lockfile (`backend/uv.lock`, `frontend/package-lock.json`).
On a lockfile merge conflict, don't hand-edit: take one side, then run
`uv lock --directory backend` or `npm --prefix frontend install`.

## Layout

```
backend/    app/main.py (API), app/worker.py (background worker), tests/
frontend/   src/ (React)
```

- Put API routes under `/api/`. The Vite dev server proxies that path to the backend,
  so the frontend can just `fetch('/api/...')`.
- Secrets go in `.env` files, which are git-ignored. Commit a `.env.example` listing the variable names.
