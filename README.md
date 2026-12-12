# set-to-social

FastAPI backend (managed by [uv](https://docs.astral.sh/uv/)) and a React + TypeScript + Vite frontend.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/) (it downloads the right Python for you)
- [Node.js](https://nodejs.org/) 22 LTS (20.19+ or 22.12+ also work), which includes npm
- Git

## Get started

```sh
git clone https://github.com/Biancaaq/set-to-social.git
cd set-to-social
npm run setup
# Copy .env.example to .env at the repo root and fill in the values you need.
npm run dev
```

Use a single root `.env` next to `package.json`; `npm run dev` reads it for both FastAPI and Vite. Move any local values from `backend/.env` and `frontend/.env.local` into that root file, then restart both dev servers. Keep backend secrets unprefixed by `VITE_`, since those variables are public in the browser. Production continues to use its existing environment settings.

- App: http://localhost:5173
- Fan upload page for the festival event: http://localhost:5173/e/FestivalMainStage
- API docs: http://127.0.0.1:8000/docs

The API keeps its SQLite database and uploaded videos in `backend/data/` (git-ignored).
Set `SETTOSOCIAL_DATA_DIR` to put them somewhere else. A new database starts with one
festival event, `#FestivalMainStage`, until the event setup screen exists.

Each upload gets a compressed copy (540p, 30 fps, about 1 Mbit/s) made with
[ffmpeg](https://ffmpeg.org/download.html) by a background worker in the API. Put
`ffmpeg` on your PATH, or set `SETTOSOCIAL_FFMPEG` to its full path. Without it, uploads
still work, and their copies are made once ffmpeg is there and the API restarts.

### Staff area and demo mode

Staff routes (`/api/admin`) need a Google sign-in whose owner or admin role is set in
`SETTOSOCIAL_OWNER_EMAILS` or granted by an owner. To try the whole pipeline alone on your own
computer, set `SETTOSOCIAL_DEMO_MODE=1` in the root `.env` and restart the API. Then:

- Requests from this computer act as a local owner without signing in. This only applies when the
  `Host` is `localhost`, `127.0.0.1` or `[::1]`, any `Origin` is too, and no Cloudflare header is
  present. Google sign-in still works and takes over.
- Every clip counts as its own camera, so one person's uploads are enough for a video.

Never set it on a deployed server.

The flow at http://localhost:5173/staff: **upload** clips, **Select & Sync** the segments (automatic,
manual or swipe), then play and download the finished **video**. Sync runs in the background once
new clips are processed; its screen is hidden for now, at `/staff/sync`.

Demo mode doesn't make a video from the choice. Whatever is chosen, it waits 10 s and shows the
a video that already exists, preferably the event's own (`backend/app/demo.py`). Nothing is rendered
for it. To make an event's video ahead of time:

    uv run --directory backend python -m app.demo <hashtag>

### Admin dashboard

http://localhost:5173/admin lists every uploaded clip and makes the event's video from them,
with the finished video at the top. It needs the same sign-in as the staff area (or demo mode).

A video needs processed clips from at least two different people (two uploads in demo mode). Each clip is placed on
the music's timeline by matching its sound to the longest clip's (`backend/app/pipeline/sync.py`,
which uses `backend/app/sync`). A clip that can't be matched with confidence, or drifts too
far, is left out of the video instead of being guessed. There's no soundboard upload in the
dashboard yet, so the longest clip's sound is the music; the sync screen at
`/e/<hashtag>/sync` can use a soundboard recording.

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
