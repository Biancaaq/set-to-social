import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  type SyncGroup,
  type SyncReport,
  type SyncStatus,
  getResults,
  Unreachable,
  getStatus,
  previewUrl,
  runSync,
} from './api'
import { MAX_NUDGE, type Live, type Videos, localTime, newLive, pause, play, refresh, seek, step } from './player'
import './SyncPage.css'

const formatTime = (s: number) => {
  const sign = s < 0 ? '-' : ''
  const a = Math.abs(s)
  return `${sign}${Math.floor(a / 60)}:${(a % 60).toFixed(1).padStart(4, '0')}`
}
const formatMs = (s: number) => `${s >= 0 ? '+' : ''}${Math.round(s * 1000)} ms`
const nudgeKey = (clipId: string) => `nudge:${clipId}`

function readNudges(group: SyncGroup): Record<string, number> {
  const nudges: Record<string, number> = {}
  for (const clip of group.clips) {
    try {
      nudges[clip.id] = Number(localStorage.getItem(nudgeKey(clip.id))) || 0
    } catch {
      nudges[clip.id] = 0
    }
  }
  return nudges
}

export default function SyncPage({ hashtag }: { hashtag: string }) {
  const [report, setReport] = useState<SyncReport | null | undefined>(undefined)
  const [status, setStatus] = useState<SyncStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState(0)
  const [reload, setReload] = useState(0)

  // Load what is saved, and follow a run that is already going.
  useEffect(() => {
    let cancelled = false
    let timer: number | undefined
    const load = () => {
      Promise.all([getResults(hashtag), getStatus(hashtag)])
        .then(([saved, state]) => {
          if (cancelled) return
          setReport(saved)
          setStatus(state)
          setError(state.error)
          if (state.running) timer = window.setTimeout(load, 1500)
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
        })
    }
    load()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [hashtag, reload])

  const start = () => {
    setError(null)
    runSync(hashtag)
      .then((state) => {
        setStatus(state)
        setReload((n) => n + 1) // the loop above then follows it until it is done
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'Something went wrong.'))
  }

  const running = status?.running ?? false
  const group = report?.groups[Math.min(selected, (report?.groups.length ?? 1) - 1)]

  return (
    <div className="sv">
      <header className="sv-header">
        <h1>Synced footage</h1>
        <span className="sv-dim">#{hashtag}</span>
        <button type="button" className="sv-button" onClick={start} disabled={running}>
          {running ? 'Syncing…' : report ? 'Run sync again' : 'Run sync'}
        </button>
        {running && (
          <span className="sv-dim">
            {status && status.total > 0 ? `matching ${status.done} of ${status.total} pairs` : 'reading audio…'}
          </span>
        )}
        {report && !running && (
          <span className="sv-dim">computed {report.generated_at.replace('T', ' ').replace('+00:00', ' UTC')}</span>
        )}
      </header>

      {error && <p className="sv-error" role="alert">{error}</p>}
      {report === undefined && !error && <p className="sv-dim">Loading…</p>}
      {report === null && !running && (
        <p className="sv-dim">
          Nothing is synced yet. Sync matches the clips that filmed the same moment, so it needs at least two
          uploaded clips. Press Run sync.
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
          {group ? (
            <GroupPlayer key={`${report.generated_at}-${group.id}`} group={group} />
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

function GroupPlayer({ group }: { group: SyncGroup }) {
  const [nudges, setNudges] = useState(() => readNudges(group))
  const [listening, setListening] = useState(group.reference)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [time, setTime] = useState(0)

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
      try {
        localStorage.setItem(nudgeKey(id), String(value))
      } catch {
        // Private browsing: the nudge still works, it just isn't kept.
      }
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
          before it hears it, so nudge a clip if its picture looks early or late. Nudges stay in this browser.
        </p>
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
