# set-to-social

FastAPI backend (managed by [uv](https://docs.astral.sh/uv/)) and a React + TypeScript + Vite frontend.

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

Once setup succeeds, start the frontend and API together:

```powershell
npm run dev
```

Local dev does not read `.env` or require Firebase or Meta credentials. Public pages, fan uploads,
and the sample staff Event, Footage, and Review screens stay available. Google sign-in, Access,
Submissions, the live Admin and Sync screens, and signed Instagram invitations are not available
in the local preview. The API still enforces staff authorization; dev is not an auth bypass.

- App: http://localhost:5173
- Fan upload: http://localhost:5173/e/FestivalMainStage
- API docs: http://127.0.0.1:8001/docs

Both servers bind to loopback. Local SQLite and uploads live in the git-ignored `backend/data/dev/`.
A fresh database starts with the `#FestivalMainStage` event.

Production keeps its current settings and Firebase project. Vite builds still accept `VITE_*` settings from the root environment; never put secrets in variables with that prefix.

Each upload gets a compressed copy (540p, 30 fps, about 1 Mbit/s) made with
[ffmpeg](https://ffmpeg.org/download.html) by a background worker in the API. Put
`ffmpeg` on your PATH, or set `SETTOSOCIAL_FFMPEG` to its full path. Without it, uploads
still work, and their copies are made once ffmpeg is there and the API restarts.

### Admin dashboard

The configured live `/admin` dashboard requires organizer sign-in and the appropriate staff
role. It shows uploaded clips and lets staff create the event's video.

A video needs processed clips from at least two different people. Each clip is placed on
the music's timeline by matching its sound to the longest clip's (`backend/app/pipeline/sync.py`,
which uses `backend/app/sync`). A clip that can't be matched with confidence, or drifts too
far, is left out of the video instead of being guessed. There's no soundboard upload in the
dashboard yet, so the longest clip's sound is the music; the sync screen at
`/e/<hashtag>/sync` can use a soundboard recording.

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
- **It updates itself:** `SETTOSOCIAL_AUTO_REPLAY_DELAY_S` (default 120) after the last
  clip of an event is processed, the API syncs the event and names the songs of footage
  that has none yet. `SETTOSOCIAL_AUTO_REPLAY=0` turns this off.
- **From a terminal:** `uv run --directory backend python -m app.replay.run <hashtag>
  --data-dir data [--skip-sync] [--only CLIP ...] [--hide CLIP ...] [--unhide CLIP ...]
  [--publish]` does the same, and `--hide` keeps clips out of the replay.
- **Upload links:** the site's "Upload clips" buttons lead to `VITE_UPLOAD_EVENT` (the
  live event's hashtag, set when building the site), else to the demo event.

#### Choosing the segments

"Create clip" makes the video by itself. The other two buttons stop after the planner has
found more camera segments than the video needs (up to 3 for each of its slots, the stretches
between two cuts), and let you decide which go in:

- **Choose the segments** (manual): every slot with its segments as small looping previews.
  Choose one per slot, or reject the ones you don't want.
- **Mix: swipe through segments**: one short segment at a time, playing, as a stack of cards.
  Swipe or drag right (or the Keep button, or the right arrow key) to keep it for its slot,
  left (Reject, left arrow) to reject it. Backspace or Z undoes the last choice. A bar shows how
  many of the video's slots are chosen. A kept segment skips the slot's other segments, and the
  last option left for a slot can't be rejected.

You can switch between the two while choosing. Every decision is saved at once, so reloading the
page keeps them. "Make the video" then renders the saved choice, the same way for both modes:

- Only one segment can be kept for a slot (choosing another one replaces it).
- A slot you leave open gets the best segment you haven't rejected (the automatic pick if allowed),
  so choosing nothing gives the automatic video. The page says which slots will be filled that way.
- A slot whose segments were all rejected can't be made: take one rejection back.
- Cuts stay on the music's beats, whatever you choose. If neighboring slots end up on the same
  camera they become one shot (except at a drop), and the sound is the same as the automatic video's.
- If making the video fails, "Choose again" reopens the choice with your decisions kept, so you can
  change something or just press "Make the video" again. It is offered only while that video is the
  newest one and its segments were found. If a chosen clip is gone, the same error shows again.
- Starting a new clip, or "Discard", drops the segments you were choosing from.

The page should show `API: ok`. Stop both servers with Ctrl+C.

## Commands (from the repo root)

| Command | What it does |
| --- | --- |
| `npm run setup` | Install exactly what the lockfiles say. Re-run after pulling dependency changes. |
| `npm run dev` | Run API and web with hot reload |
| `npm run dev:api` / `npm run dev:web` | Run just one of them |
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
backend/    app/main.py (API), tests/
frontend/   src/ (React)
```

- Put API routes under `/api/`. The Vite dev server proxies that path to the backend,
  so the frontend can just `fetch('/api/...')`.
- Secrets go in `.env` files, which are git-ignored. Commit a `.env.example` listing the variable names.
