# Plan: the whole pipeline in the staff UI

Goal: one person, with no sign-in on their own computer, goes **upload → sync → select → final
video** without leaving the staff area.

## Local app

The loopback-only `npm run dev` launcher starts a separate FastAPI app (`app.local_dev`) and worker
(`app.local_worker`). Production stays fail-closed even if an old environment flag is set. A local
request without a session may act as a sample owner only when its Host and Origin are local and no
Cloudflare headers are present. Locally each clip counts as its own camera, so one person can try
the whole pipeline. Google auth remains required in production.

## Who does what

Staff choose segments and render. Everything else is the worker's (`backend/app/worker.py`): it
compresses uploads, syncs, and prepares up to 3 drafts from different moments, again whenever the
clips, the soundboard recording or a nudge change (`backend/app/prepare.py`). The database is its
queue, and renders staff asked for go first.

## Screens

Tabs in `StaffShell`, in pipeline order. All read the same polled dashboard; `?event=` picks the
event, with the event that has the newest footage as default.

| Tab | Path | Content |
| --- | --- | --- |
| Event | `/staff` | The three steps with live counts, and the next thing to do |
| Upload | `/staff/footage` | Upload box (same code as the fan page) and the real clips |
| Select | `/staff/review` | The drafts, each to swipe through or pick from a list, then render |
| Video | `/staff/video` | Renders in progress, and every video with caption and download |
| Sync | `/staff/sync` | The sync result, nudges and the soundboard upload |

A step strip under the tabs shows which steps are done and links to the next one. Steps guide, they
don't lock.

## API contract

`GET /api/admin/session` → `{email, role, can_edit, can_manage_access}`, or 401. In production the
gateway doesn't list it, so it answers 404 and the page falls back to Google sign-in.

`GET /api/admin/events/{hashtag}` is typed as `Dashboard` in `frontend/src/admin/api.ts`: `worker`,
`sync`, `preparation`, `drafts`, `videos`, `jobs` (queued, running, failed), `blocked` and `clips`.

A video is one row of `renders`: `review` (a draft) → `queued` → `running` → `done` or `failed`.
On `/api/admin/renders/{id}`: `review`, `selection`, `finish` (render), `cancel` (discard a draft or
a failed video), `retry` (failed → draft) and `reopen` (finished → a copy as a draft).

## Done when

- `npm run check` passes, with tests for local access being refused in each unsafe case.
- In a browser, signed out: upload several clips at `/staff/footage`, wait for the drafts, render
  one, and play and download the finished video.

## Not in this plan

Publishing, approving drafts, Wrapped and reward codes have no API yet. They stay marked as samples.
