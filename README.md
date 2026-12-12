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
npm run dev
```

- App: http://localhost:5173
- Fan upload page for the demo event: http://localhost:5173/e/DemoFestMainStage
- API docs: http://127.0.0.1:8000/docs

The API keeps its SQLite database and uploaded videos in `backend/data/` (git-ignored).
Set `SETTOSOCIAL_DATA_DIR` to put them somewhere else. A new database starts with one
demo event, `#DemoFestMainStage`, until the event setup screen exists.

Each upload gets a compressed copy (540p, 30 fps, about 1 Mbit/s) made with
[ffmpeg](https://ffmpeg.org/download.html) by a background worker in the API. Put
`ffmpeg` on your PATH, or set `SETTOSOCIAL_FFMPEG` to its full path. Without it, uploads
still work, and their copies are made once ffmpeg is there and the API restarts.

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
