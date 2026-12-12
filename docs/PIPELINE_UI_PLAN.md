# Plan: the whole pipeline in the staff UI

Goal: one person, with no sign-in on their own computer, goes **upload → sync → select → final
video** without leaving the staff area.

## Where things stand

| Step | Backend | UI today |
| --- | --- | --- |
| Upload | Done (`uploads.py`, worker compresses) | Fan page `/e/<hashtag>` only |
| Sync | Done (`sync/routes.py`) | Real, at `/staff/sync` |
| Select | Done (`renders/{id}/review`, `selection`, `finish`) | Real but only inside `/admin`; `/staff/review` is sample data |
| Final video | Done (`renders/{id}/video`) | Only inside `/admin` |
| Hub, Footage | `GET /api/admin/events/{hashtag}` has the data | Sample data |

Two things block a single user:

1. Every `/api/admin` route needs a Google session, whose cookie is tied to the production site.
2. A video needs two *people*. All uploads from one browser are one person.

## Demo mode

`SETTOSOCIAL_DEMO_MODE=1` in the root `.env`. Off by default. It does two things:

- **No sign-in.** A request with no session acts as a local owner, only if *all* of these hold: the
  flag is on; the `Host` is `localhost`, `127.0.0.1` or `[::1]`; `Origin` is absent or is also one of
  those; there is no Cloudflare header (`cf-connecting-ip`, `cf-ray`). The production API is reached
  through a local tunnel, so the client's IP alone proves nothing. Google sign-in still works.
- **Every clip is its own camera**, so one person's uploads can make a video.

## Screens

Tabs in `StaffShell`, in pipeline order. All read the same polled dashboard; `?event=` picks the
event, with the event that has the newest footage as default.

| Tab | Path | Content |
| --- | --- | --- |
| Event | `/staff` | The four steps with live counts, and the next thing to do |
| Upload | `/staff/footage` | Upload box (same code as the fan page) and the real clips |
| Sync | `/staff/sync` | Existing sync screen |
| Select | `/staff/review` | Automatic, manual or swipe; existing `admin/Review` |
| Video | `/staff/video` | Progress, the final video, caption, download |

A step strip under the tabs shows which steps are done and links to the next one. Steps guide, they
don't lock: the video maker places clips itself, so sync is recommended and never forced.

## API contract between the two agents

`GET /api/admin/session` → `{email, role, can_edit, can_manage_access}`, or 401. In production the
gateway doesn't list it, so it answers 404 and the page falls back to Google sign-in.

`GET /api/admin/events/{hashtag}` gains:

```ts
sync: {
  running: boolean; done: number; total: number; error: string | null
  has_reference: boolean
  generated_at: string | null  // null: never run
  placed: number               // clips with status 'synced'
  unsynced: number             // clips with status 'unsynced'
  pending: number              // processed clips the last sync hasn't seen ('compressed')
}
```

## Work split (no file is edited by both)

**Agent A: API and access.** `backend/**`, `.env.example`, `README.md`,
`frontend/src/admin/api.ts`, `frontend/src/admin/AdminPage.tsx`, `frontend/src/staff/StaffArea.tsx`.

**Agent B: screens.** Everything else in `frontend/src`: `App.tsx`, `staff/*` (except
`StaffArea.tsx`), `upload/*`, `sync/*`, `ui/SiteHeader.tsx`, `admin/Review.tsx`.

## Done when

- `npm run check` passes, with tests for demo mode being refused in each unsafe case.
- In a browser, signed out: upload several clips at `/staff/footage`, run sync, choose segments, and
  play and download the finished video.

## Not in this plan

Publishing, approving drafts, Wrapped and reward codes have no API yet. They stay marked as samples.
