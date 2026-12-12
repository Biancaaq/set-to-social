# Deploying the background worker

For whoever upgrades the server. Read [DEPLOYMENT.md](DEPLOYMENT.md) for how production is put
together; this file only covers what the background worker changes.

## What changed, and why there is a second service

Until now the API process did all the slow work itself, on threads: compressing uploads, syncing,
and rendering videos. Now the API only records requests in the database, and a separate process,
`python -m app.worker`, does the work.

**Without the worker, nothing is processed.** Uploads are still accepted, but they stay "Waiting to
be processed", and the staff screens show "The background worker isn't running".

What the worker does, in this order of priority, one job at a time:

1. Renders the videos staff asked for, oldest request first.
2. Makes the compressed copy of each new upload.
3. On its own, once an event has no uploads arriving: syncs the clips, then prepares up to 3
   drafts from different moments. It does this again when clips, the soundboard recording or a
   nudge change. A step that failed is not repeated until one of those changes.

Staff no longer start sync or choose a "video mode". They pick segments in a draft (or not) and
press Render. An event can have several drafts and videos at once.

The API routes `POST /api/admin/events/{hashtag}/renders` and
`POST /api/admin/sync/events/{hashtag}/run` are gone, and
`POST /api/admin/renders/{id}/reopen` is new. `frontend/public/_worker.js` (the Pages gateway,
unrelated to this worker) is updated to match. If the private-origin tunnel has its own path
allowlist, add `reopen` there too.

## Before you start: find out how the API runs

The repository does not contain the API's systemd unit, so read it on the server:

```sh
systemctl cat set-to-social.service
systemctl show set-to-social.service -p User -p Group -p DynamicUser -p WorkingDirectory -p EnvironmentFiles -p ExecStart
```

The worker needs the same user, group, working directory (the `backend/` folder of the release,
the one containing `app/`), EnvironmentFile and Python environment.

Check that the data directory is set. `SETTOSOCIAL_DATA_DIR` must reach both services, normally
`/var/lib/set-to-social` through the EnvironmentFile. If it is missing, the worker quietly uses
`backend/data` inside the release instead. If the API gets it from an `Environment=` line in its
unit, copy that line into the worker's unit.

Keep the data directory on a local Linux filesystem. The database now uses SQLite's WAL mode, which
does not work on network shares and should not be put under `/mnt/c` in WSL.

## ffmpeg

`ffmpeg` and `ffprobe` must be installed, on the service's `PATH`, or `SETTOSOCIAL_FFMPEG` must hold
the full path to `ffmpeg` (with `ffprobe` beside it). The render needs `libx264`, and HDR footage
needs the `zscale` filter (libzimg). An NVIDIA encoder is used when it works, else the CPU.

```sh
ffmpeg -version
ffmpeg -hide_banner -filters | grep zscale
ffmpeg -hide_banner -encoders | grep libx264
```

## The unit

Save as `/etc/systemd/system/set-to-social-worker.service`, replacing everything in `<...>` with
what the API's unit uses:

```ini
[Unit]
Description=Set-to-Social background worker
After=network.target set-to-social.service
# Deliberately no Requires= or PartOf=: restarting the API must not stop a render.

[Service]
User=<same as the API>
Group=<same as the API>
WorkingDirectory=<same as the API: the release's backend directory>
EnvironmentFile=<same file as the API>
# Mirror the API's ExecStart, running "python -m app.worker" instead of uvicorn. For example
# <backend>/.venv/bin/python -m app.worker
ExecStart=<python of the same environment> -m app.worker
Restart=always
RestartSec=5
# Lets the API and the rest of the machine go first. Remove if renders are too slow.
Nice=10

[Install]
WantedBy=multi-user.target
```

If the API's unit has sandboxing or state settings (`DynamicUser=`, `StateDirectory=`,
`ReadWritePaths=`, `ProtectSystem=`), copy them: the worker writes to the same data directory.

Never start `app.local_worker` or `app.local_dev` on a server. They are for the local development
app, where each clip counts as its own camera and no sign-in is needed.

## Database upgrade and backup

The upgrade runs by itself when either process starts, and only one of them does it at a time.
It:

- switches the database to WAL mode (files `app.db-wal` and `app.db-shm` appear beside it);
- adds the columns `renders.touched` and `renders.queued_at`, and the tables `preparations` and
  `worker_heartbeat`;
- cancels waiting and failed videos that have no segments saved (the old "automatic" ones);
- keeps finished videos, and drafts staff already made choices in. Drafts without any choice are
  replaced by the worker's new ones.

**Back up first.** Stop the API, then copy the whole data directory:

```sh
sudo systemctl stop set-to-social.service
sudo cp -a /var/lib/set-to-social /var/lib/set-to-social.before-worker
```

If there is no room for the uploads, back up at least `app.db` and `sync/`. With the services
stopped, copy `app.db` together with any `app.db-wal` and `app.db-shm` next to it. While they run,
copying `app.db` alone can lose data; use `sqlite3 app.db ".backup backup.db"`.

## Order of steps

Merging to the mirror's `main` publishes the new frontend within minutes, if Pages publishing is on.
The new staff screens don't work with the old API, and the old ones only partly with the new API.
So do the backend right after the merge, at a quiet time, or keep `CLOUDFLARE_PAGES_ENABLED` off
until step 6 is done.

1. Check ffmpeg and read the API's unit (above).
2. Stop the API and back up the data.
3. Install the new release as you normally do, including its locked dependencies
   (`uv sync --locked --no-dev` in `backend/`, or your usual equivalent).
4. Create the worker unit, then `sudo systemctl daemon-reload`.
5. `sudo systemctl start set-to-social.service`, then
   `sudo systemctl enable --now set-to-social-worker.service`.
6. Verify (below), then publish the frontend.

**On its first start the worker syncs and prepares drafts for every event that has at least two
usable clips, including old ones.** Expect it to be busy for a while.

## Verify

```sh
systemctl is-active set-to-social.service set-to-social-worker.service
curl -fsS http://127.0.0.1:8765/api/health
journalctl -u set-to-social-worker.service -n 50
```

- The log says `Worker started for /var/lib/set-to-social`. Check the path.
- `sqlite3 /var/lib/set-to-social/app.db "select * from worker_heartbeat"` shows one row whose first
  number (seconds since 1970) keeps increasing, and `has_ffmpeg` is 1.
- The signed-in `/admin` page shows no "background worker isn't running" warning.
- Upload two synthetic clips from two different accounts, filming the same 15 seconds or more.
  They should become ready, then drafts appear without anyone pressing anything. Press Render and
  play the video.
- `sudo systemctl restart set-to-social.service` during that render: the render carries on.

## Logs, restarts and stuck jobs

- Logs: `journalctl -u set-to-social-worker.service -f`. Failures are logged with a traceback, and
  staff see a short reason on the dashboard.
- Restarting the API does not touch the worker's job.
- Restarting or stopping the worker abandons the current job; it is done again from the start when
  the worker runs again. A long render loses its progress, so check the dashboard first.
- Only one worker can run per data directory (a lock on `worker.lock`). A second one exits with
  "Another worker is already running". The system frees the lock when a process dies, so never
  delete the file.
- With the worker stopped, the dashboard says so within about 15 seconds.
- A job that kills the whole process (running out of memory, say) is retried at every restart.
  Find it in the log. For a video, stop the worker and set that row of `renders` to `failed`;
  staff can then discard it.
- To force an event to be prepared again, delete its rows from `preparations`.
- DEPLOYMENT.md says to "keep one worker" for message deduplication. That means one uvicorn process
  of the API, and still applies.

## Resources

- One job at a time, but ffmpeg and the analysis use several cores and the disk.
- Memory: analyzing the music took 560 MB for a 29-minute recording on the development laptop, on
  top of Python and ffmpeg.
- Time, on a Windows development laptop with 10 short clips (about 6 minutes of footage): sync a few
  seconds, preparing drafts about a minute, rendering a 20-second video about 30 seconds. **Not
  measured on the server.**
- Disk: each 20-second video was about 40 MB, and nothing deletes old ones. Drafts add only small
  database rows and cached scores.

## Rollback

1. `sudo systemctl disable --now set-to-social-worker.service`
2. Stop the API, install the previous release, and restore the previous Pages deployment as well.
3. The previous code should run on the upgraded database, which only gained columns and tables.
   To undo the upgrade completely, restore the backup; uploads made since are then lost.
4. Start the API.

## Not verified

- Nothing here has run on Linux, WSL or systemd. The worker and its database upgrade were tried on
  Windows only, so the Linux side of the lock (`fcntl`, in `backend/app/lock.py`) has never run.
- The API's unit, user, paths, EnvironmentFile and release procedure are not in the repository.
- The server's ffmpeg build, NVIDIA encoding there, and its speed and memory.
- Rollback to the previous release was not tried.
- This file covers the worker only. Other features merged around the same time (such as video
  templates, or posting and export) may need their own settings or steps.
