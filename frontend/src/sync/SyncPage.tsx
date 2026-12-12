import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  type SyncGroup,
  type SyncReport,
  type SyncStatus,
  deleteReference,
  exportGroup,
  getResults,
  SIGN_IN_MESSAGE,
  Unreachable,
  getStatus,
  previewUrl,
  saveNudge,
  uploadReference,
} from './api'
import {
  MAX_NUDGE,
  type Live,
  type Videos,
  defaultListener,
  localTime,
  newLive,
  pause,
  play,
  refresh,
  seek,
  step,
} from './player'
import './SyncPage.css'

const formatTime = (s: number) => {
  const sign = s < 0 ? '-' : ''
  const a = Math.abs(s)
  return `${sign}${Math.floor(a / 60)}:${(a % 60).toFixed(1).padStart(4, '0')}`
}
const formatMs = (s: number) => `${s >= 0 ? '+' : ''}${Math.round(s * 1000)} ms`
/** The player's timeline starts where the first clip does, not at the start of a long recording. */
const fromOrigin = (group: SyncGroup): SyncGroup => ({
  ...group,
  duration: group.duration - group.origin,
  clips: group.clips.map((c) => ({ ...c, offset: c.offset - group.origin })),
})

const savedNudges = (group: SyncGroup): Record<string, number> =>
  Object.fromEntries(group.clips.map((clip) => [clip.id, clip.nudge ?? 0]))

export default function SyncPage({ hashtag, embedded = false }: { hashtag: string; embedded?: boolean }) {
  const [report, setReport] = useState<SyncReport | null | undefined>(undefined)
  const [status, setStatus] = useState<SyncStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState(0)
  const [reload, setReload] = useState(0)

  // Load what is saved, and keep following: the server syncs on its own.
  useEffect(() => {
    let cancelled = false
    let timer: number | undefined
    const load = () => {
      Promise.all([getResults(hashtag), getStatus(hashtag)])
        .then(([saved, state]) => {
          if (cancelled) return
          // The same report stays the same object, or the player would restart.
          setReport((current) => (current && current.generated_at === saved?.generated_at ? current : saved))
          setStatus(state)
          const busy = state.state === 'running' || state.state === 'waiting'
          timer = window.setTimeout(load, busy ? 1500 : 5000)
        })
        .catch((e: unknown) => {
          if (cancelled) return
          if (e instanceof Unreachable) {
            // The API usually starts after the page, so keep trying until it answers.
            timer = window.setTimeout(load, 2000)
            return
          }
          setError(e instanceof Error ? e.message : 'Something went wrong.')
          setReport((current) => current ?? null)
          timer = window.setTimeout(load, 5000)
        })
    }
    load()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [hashtag, reload])

  const addReference = (file: File | undefined) => {
    if (!file) return
    setError(null)
    setUploading(true)
    uploadReference(hashtag, file)
      .then(() => setReload((n) => n + 1))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'The upload failed.'))
      .finally(() => setUploading(false))
  }
  const removeReference = () => {
    setError(null)
    deleteReference(hashtag)
      .then(() => setReload((n) => n + 1))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'Something went wrong.'))
  }

  const running = status?.state === 'running'
  const waiting = status?.state === 'waiting'
  const problem = error ?? status?.error
  const hasReference = status?.has_reference ?? false
  const stale = report !== null && report !== undefined && hasReference !== (report.mode === 'soundboard')
  const group = report?.groups[Math.min(selected, (report?.groups.length ?? 1) - 1)]
  // The same object each render, or the player would restart every time this page updates.
  const playable = useMemo(() => (group ? fromOrigin(group) : null), [group])
  const [uploading, setUploading] = useState(false)

  return (
    <div className="sv">
      <header className="sv-header">
        {!embedded && <h1>Synced footage</h1>}
        <span className="sv-dim">#{hashtag}</span>
        {running && (
          <span className="sv-dim" role="status">
            Syncing: {status && status.total > 0 ? `matching ${status.done} of ${status.total} pairs` : 'reading audio…'}
          </span>
        )}
        {waiting && (
          <span className="sv-dim" role="status">Waiting to sync. It starts on its own once all the clips are in.</span>
        )}
        {report && !running && !waiting && (
          <span className="sv-dim">computed {report.generated_at.replace('T', ' ').replace('+00:00', ' UTC')}</span>
        )}
      </header>

      <div className="sv-reference">
        {hasReference ? (
          <>
            <span className="sv-pill">Soundboard recording added</span>
            <button type="button" className="sv-small" onClick={removeReference} disabled={running}>remove</button>
          </>
        ) : (
          <label className="sv-dim">
            Soundboard recording (recommended, optional){' '}
            <input
              type="file"
              accept="audio/*,video/*,.wav,.flac,.mp3,.m4a,.aac"
              disabled={uploading || running}
              onChange={(e) => addReference(e.target.files?.[0])}
            />
          </label>
        )}
        {uploading && <span className="sv-dim">uploading…</span>}
        {report && (
          <span className="sv-dim">
            {report.mode === 'soundboard'
              ? 'Clips are matched to the soundboard recording.'
              : 'No soundboard recording: clips are matched to each other.'}
          </span>
        )}
        {stale && <span className="sv-warn">The recording changed since this sync. A new one runs on its own.</span>}
      </div>

      {problem && (
        <p className="sv-error" role="alert">
          {problem} {problem === SIGN_IN_MESSAGE && <a href="/admin">Open the sign-in</a>}
        </p>
      )}
      {report === undefined && !error && <p className="sv-dim">Loading…</p>}
      {report === null && !running && (
        <p className="sv-dim">
          Nothing is synced yet. Sync matches the clips that filmed the same moment, so it starts on its own once
          at least two clips with sound are processed.
        </p>
      )}

      {report && (
        <>
          <div className="sv-tabs" role="tablist">
            {report.groups.map((g, i) => (
              <button
                key={g.id}
                type="button"
                role="tab"
                className="sv-tab"
                aria-selected={g === group}
                onClick={() => setSelected(i)}
              >
                Group {g.id + 1} · {g.clips.length} clips · {formatTime(g.duration)}
              </button>
            ))}
          </div>
          {group && playable ? (
            <GroupPlayer key={`${report.generated_at}-${group.id}`} group={playable} hashtag={hashtag} />
          ) : (
            <p className="sv-dim">
              No clips could be synced. Sync needs at least two clips that filmed the same moment.
            </p>
          )}
          <Unsynced report={report} />
          {report.conflicts.map((c) => (
            <p key={c} className="sv-error">{c}</p>
          ))}
          <Matches report={report} />
        </>
      )}
    </div>
  )
}

function GroupPlayer({ group, hashtag }: { group: SyncGroup; hashtag: string }) {
  const [nudges, setNudges] = useState(() => savedNudges(group))
  const [listening, setListening] = useState(() => defaultListener(group))
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [time, setTime] = useState(0)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [exported, setExported] = useState<{ event_json: string; command: string } | null>(null)
  const [exportError, setExportError] = useState<string | null>(null)

  const videos = useRef<Videos>(new Map())
  const live = useRef<Live>(newLive(group, nudges))

  // One stable ref callback per clip, so the map isn't rebuilt on every render.
  const refs = useMemo(
    () =>
      Object.fromEntries(
        group.clips.map((clip) => [
          clip.id,
          (el: HTMLVideoElement | null) => {
            if (el) videos.current.set(clip.id, el)
            else videos.current.delete(clip.id)
          },
        ]),
      ),
    [group],
  )

  // Only the clip being listened to makes sound.
  useEffect(() => {
    for (const [id, video] of videos.current) video.muted = id !== listening
  }, [listening, group])

  useEffect(() => {
    let frame = 0
    let lastUi = 0
    const tick = (now: number) => {
      const ended = step(group, live.current, videos.current, now)
      if (ended) setPlaying(false)
      if (now - lastUi > 100 || ended) {
        lastUi = now
        setTime(live.current.t)
      }
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    const current = videos.current
    return () => {
      cancelAnimationFrame(frame)
      for (const video of current.values()) video.pause()
    }
  }, [group])

  const makeEventFile = () => {
    setExportError(null)
    exportGroup(hashtag, group.id)
      .then(setExported)
      .catch((e: unknown) => setExportError(e instanceof Error ? e.message : 'The export failed.'))
  }
  const goTo = (t: number) => {
    seek(group, live.current, videos.current, t)
    setTime(live.current.t)
  }
  const toggle = () => {
    if (live.current.playing) pause(group, live.current, videos.current)
    else play(group, live.current, videos.current, performance.now())
    setPlaying(live.current.playing)
    setTime(live.current.t)
  }
  const changeSpeed = (s: number) => {
    live.current.speed = s
    setSpeed(s)
    refresh(group, live.current, videos.current)
  }
  const listen = (id: string) => {
    live.current.listening = id
    live.current.follow = false
    setListening(id)
  }
  const nudge = useCallback(
    (id: string, to: number) => {
      const value = Math.max(-MAX_NUDGE, Math.min(MAX_NUDGE, to))
      live.current.nudges = { ...live.current.nudges, [id]: value }
      setNudges(live.current.nudges)
      saveNudge(id, Math.round(value * 1000))
        .then(() => setSaveError(null))
        .catch((e: unknown) => setSaveError(e instanceof Error ? e.message : 'The nudge was not saved.'))
      seek(group, live.current, videos.current, live.current.t)
    },
    [group],
  )

  return (
    <>
      <div className="sv-grid">
        {group.clips.map((clip) => {
          const n = nudges[clip.id] ?? 0
          const lt = localTime(clip, time, n)
          const out = lt < 0 || lt > clip.duration
          return (
            <div key={clip.id} className={`sv-tile${clip.id === listening ? ' sv-listening' : ''}`}>
              <div className="sv-screen" onClick={() => listen(clip.id)}>
                <video ref={refs[clip.id]} src={previewUrl(clip.id)} preload="auto" playsInline />
                {out && <div className="sv-off">Not filming at this moment</div>}
              </div>
              <div className="sv-meta">
                <div className="sv-name" title={clip.name}>{clip.name}</div>
                <div className="sv-row">
                  <span className="sv-pill">starts {formatTime(clip.offset)}</span>
                  <span className="sv-pill" title="How sure the match is">conf {Math.round(clip.confidence * 100)}%</span>
                  {clip.id === group.reference && <span className="sv-pill">reference</span>}
                  {clip.id === listening && <span className="sv-pill">listening</span>}
                  {Math.abs(clip.rate - 1) > 5e-6 && (
                    <span className="sv-pill" title="Recorder clock drift">
                      drift {Math.round((clip.rate - 1) * 1e6)} ppm
                    </span>
                  )}
                </div>
                <div className="sv-row">
                  nudge
                  {[-50, -10].map((ms) => (
                    <button key={ms} type="button" className="sv-small" onClick={() => nudge(clip.id, n + ms / 1000)}>
                      {ms}
                    </button>
                  ))}
                  <span className="sv-pill">{formatMs(n)}</span>
                  {[10, 50].map((ms) => (
                    <button key={ms} type="button" className="sv-small" onClick={() => nudge(clip.id, n + ms / 1000)}>
                      +{ms}
                    </button>
                  ))}
                  <button type="button" className="sv-small" onClick={() => nudge(clip.id, 0)}>reset</button>
                </div>
              </div>
            </div>
          )
        })}
      </div>

      <div className="sv-transport">
        <div className="sv-controls">
          <button type="button" className="sv-play" onClick={toggle}>{playing ? 'Pause' : 'Play'}</button>
          <span className="sv-time">{formatTime(time)} / {formatTime(group.duration)}</span>
          <input
            type="range"
            aria-label="Timeline"
            min={0}
            max={Math.round(group.duration * 100)}
            value={Math.round(time * 100)}
            onChange={(e) => goTo(Number(e.target.value) / 100)}
          />
          <label className="sv-dim">
            speed{' '}
            <select value={speed} onChange={(e) => changeSpeed(Number(e.target.value))}>
              {[0.5, 1, 2].map((s) => (
                <option key={s} value={s}>{s}×</option>
              ))}
            </select>
          </label>
        </div>
        <div
          className="sv-lanes"
          onClick={(e) => {
            const box = e.currentTarget.getBoundingClientRect()
            goTo(((e.clientX - box.left) / box.width) * group.duration)
          }}
        >
          {group.clips.map((clip) => (
            <div key={clip.id} className="sv-lane">
              <div
                className={`sv-bar${clip.confidence < 0.6 ? ' sv-low' : ''}`}
                style={{
                  left: `${(((clip.offset + (nudges[clip.id] ?? 0)) / group.duration) * 100).toFixed(3)}%`,
                  width: `${(((clip.duration * clip.rate) / group.duration) * 100).toFixed(3)}%`,
                }}
              />
              <span className="sv-lbl">{clip.name}</span>
            </div>
          ))}
          <div className="sv-playhead" style={{ left: `${(time / group.duration) * 100}%` }} />
        </div>
        <p className="sv-dim">
          Click a video to listen to it. Sound is matched exactly, but a phone far from the speakers sees the band
          before it hears it, so nudge a clip if its picture looks early or late. Nudges are saved with the event and
          used when the video is made.
        </p>
        {saveError && <p className="sv-error" role="alert">{saveError}</p>}
        <details className="sv-export">
          <summary className="sv-dim">Export for editing (command line)</summary>
          <div className="sv-export-body">
            <button type="button" className="sv-small" onClick={makeEventFile}>Export for editing</button>
            {exportError && <span className="sv-error">{exportError}</span>}
            {exported && (
              <>
                <span className="sv-dim">Saved {exported.event_json}. To make the video:</span>
                <code>{exported.command}</code>
              </>
            )}
          </div>
        </details>
      </div>
    </>
  )
}

function Unsynced({ report }: { report: SyncReport }) {
  return (
    <section>
      <h2>Not synced ({report.unsynced.length})</h2>
      {report.unsynced.length === 0 ? (
        <p className="sv-dim">Every clip was placed.</p>
      ) : (
        <>
          <p className="sv-dim">These clips were left out on purpose. Sync never places a clip it is not sure about.</p>
          <table>
            <thead>
              <tr><th>Clip</th><th>Length</th><th>Why</th></tr>
            </thead>
            <tbody>
              {report.unsynced.map((u) => (
                <tr key={u.id}>
                  <td>{u.name}</td>
                  <td>{formatTime(u.duration)}</td>
                  <td>{u.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  )
}

function Matches({ report }: { report: SyncReport }) {
  const names = new Map([...report.groups.flatMap((g) => g.clips), ...report.unsynced].map((c) => [c.id, c.name]))
  return (
    <section>
      <h2>Matches found ({report.links.length})</h2>
      {report.links.length === 0 ? (
        <p className="sv-dim">No two clips matched.</p>
      ) : (
        <table>
          <thead>
            <tr><th>Clip</th><th>starts inside</th><th>at</th><th>windows agreeing</th><th>confidence</th></tr>
          </thead>
          <tbody>
            {report.links.map((l) => (
              <tr key={`${l.a}-${l.b}`}>
                <td>{names.get(l.b) ?? l.b}</td>
                <td>{names.get(l.a) ?? l.a}</td>
                <td>{formatTime(l.offset)}</td>
                <td>{l.windows}</td>
                <td>{Math.round(l.confidence * 100)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
