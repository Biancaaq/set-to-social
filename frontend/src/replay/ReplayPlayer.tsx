import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { PillLink } from '../ui/Pill'
import { getConcert, NotFound, videoUrl, type Concert, type Group, type Song } from './api'
import {
  clock,
  groupTime,
  localTime,
  nextCamera,
  nextFootage,
  pickCamera,
  neighbour,
  songStart,
  songTitle,
  covers,
} from './logic'
import './replay.css'

/** Gives up waiting for a camera to be ready, and shows it anyway. */
const READY_TIMEOUT_MS = 2500
/** The waiting camera is moved again once it is this far behind the picture. */
const WARM_DRIFT_S = 2.5
/** How often, while playing, the waiting camera is looked after. */
const WARM_EVERY_MS = 1500

export default function ReplayPlayer({ hashtag }: { hashtag: string }) {
  const [concert, setConcert] = useState<Concert | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    getConcert(hashtag)
      .then((c) => !cancelled && setConcert(c))
      .catch((e: Error) => !cancelled && setError(e instanceof NotFound ? 'This concert replay is not available.' : e.message))
    return () => {
      cancelled = true
    }
  }, [hashtag])

  if (error) {
    return (
      <main className="page wrap rp-page">
        <h1 className="display display-xl">Replay unavailable</h1>
        <p className="lede">{error}</p>
        <PillLink to="/events">All concerts</PillLink>
      </main>
    )
  }
  if (!concert) return <main className="page wrap rp-page"><p className="rp-dim">Loading the concert…</p></main>
  if (concert.segments.length === 0) {
    return (
      <main className="page wrap rp-page">
        <h1 className="display display-xl">{concert.event.name}</h1>
        <p className="lede">Nothing to watch yet.</p>
      </main>
    )
  }
  return <Player concert={concert} />
}

type Request = { n: number; cam: string; time: number; play: boolean }

/** What the animation loop and the video events read, which must not wait for a render. */
type Live = { n: number; time: number; playing: boolean; shown: string | null; busy: boolean; song: Song; warmed: number }

function Player({ concert }: { concert: Concert }) {
  const first = concert.segments[0]
  const [song, setSong] = useState<Song>(first)
  const [time, setTime] = useState(first.start)
  const [playing, setPlaying] = useState(false)
  const [shown, setShown] = useState<string | null>(null)
  const [scrub, setScrub] = useState<number | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const [request, setRequest] = useState<Request | null>(null)

  const videos = useRef(new Map<string, HTMLVideoElement>())
  const live = useRef<Live>({ n: 0, time: first.start, playing: false, shown: null, busy: false, song: first, warmed: 0 })
  const scrubbing = useRef<number | null>(null)
  const stage = useRef<HTMLElement>(null)

  const groupOf = useCallback(
    (s: Song): Group => concert.groups.find((g) => g.id === s.group) as Group,
    [concert],
  )
  const group = groupOf(song)
  const cameras = new Map(group.clips.map((c) => [c.id, c]))

  /** Moves to `at` in `target`, on `prefer` if it is filming there, else on the surest camera. */
  const go = useCallback(
    (target: Song, at: number, play: boolean, prefer?: string | null) => {
      const g = groupOf(target)
      let when = Math.min(Math.max(at, target.start), target.end)
      let cam = pickCamera(g, when, prefer)
      if (!cam) {
        const next = nextFootage(g, when, target.end)
        if (next === null) return false
        when = next + 0.02
        cam = pickCamera(g, when, prefer)
        if (!cam) return false
        setNote('No camera was filming for a moment, so the replay skipped ahead.')
      }
      live.current.song = target
      live.current.time = when
      live.current.busy = true
      setSong(target)
      setTime(when)
      setRequest({ n: ++live.current.n, cam: cam.id, time: when, play })
      return true
    },
    [groupOf],
  )

  const pauseAll = useCallback(() => {
    live.current.playing = false
    setPlaying(false)
    videos.current.forEach((v) => v.pause())
  }, [])

  // Change POV goes to the next camera that is filming. That camera is kept waiting a
  // little ahead of now, paused and silent, so the data for the moment you switch at
  // is already downloaded. Without this, going back to a camera that was left a while
  // ago means fetching its footage from the server at the moment of the tap.
  const warm = useCallback(() => {
    const L = live.current
    if (L.busy || !L.shown) return
    const next = nextCamera(groupOf(L.song), L.time, L.shown)
    const video = next && next.id !== L.shown ? videos.current.get(next.id) : undefined
    if (!next || !video) return
    video.muted = true
    video.preload = 'auto'
    const want = Math.max(0, localTime(next, L.time))
    if (Math.abs(video.currentTime - want) > WARM_DRIFT_S && !video.seeking) video.currentTime = want
  }, [groupOf])

  // A new request: ready the camera at the right moment, then switch to it. The old
  // camera stays on screen and keeps playing until the new one is showing, so a change
  // of POV never goes black.
  useEffect(() => {
    if (!request) return
    const video = videos.current.get(request.cam)
    const camera = concert.groups.flatMap((g) => g.clips).find((c) => c.id === request.cam)
    if (!video || !camera) return
    const L = live.current
    const previous = L.shown
    L.playing = request.play
    setPlaying(request.play)
    video.muted = true
    video.preload = 'auto'
    let finished = false
    const finish = () => {
      if (finished || L.n !== request.n) return
      finished = true
      window.clearTimeout(timer)
      video.muted = false
      videos.current.forEach((v, id) => {
        if (id !== request.cam) {
          v.pause()
          v.muted = true
        }
      })
      L.shown = request.cam
      L.busy = false
      setShown(request.cam)
      if (!request.play) video.pause()
      else if (video.paused) video.play().catch(() => {})
      warm()
    }
    const timer = window.setTimeout(finish, READY_TIMEOUT_MS)
    const afterSeek = () => {
      if (L.n !== request.n) return
      if (!request.play) return finish()
      video.addEventListener('playing', finish, { once: true })
      video.play().catch(() => {
        // The browser wouldn't start it (no tap yet): show the frame, wait for a tap.
        L.playing = false
        setPlaying(false)
        finish()
      })
    }
    if (previous && previous !== request.cam && !request.play) videos.current.get(previous)?.pause()
    const target = Math.max(0, localTime(camera, request.time))
    const seek = () => {
      // Already there (or the browser has nothing to seek yet): no 'seeked' will come.
      if (video.readyState >= 2 && Math.abs(video.currentTime - target) < 0.05) return afterSeek()
      video.addEventListener('seeked', afterSeek, { once: true })
      video.currentTime = target
    }
    if (video.readyState >= 1) seek()
    else video.addEventListener('loadedmetadata', seek, { once: true })
    return () => {
      video.removeEventListener('loadedmetadata', seek)
      video.removeEventListener('seeked', afterSeek)
      video.removeEventListener('playing', finish)
      window.clearTimeout(timer)
    }
  }, [request, concert, warm])

  // Open on the first song, paused on its first frame.
  useEffect(() => {
    const start = songStart(groupOf(first), first)
    if (start !== null) go(first, start, false)
  }, [first, go, groupOf])

  // While playing, follow the camera on screen and move on when it runs out.
  useEffect(() => {
    if (!playing) return
    const advance = (from: Song) => {
      // Songs nobody filmed are passed over.
      const next = neighbour(concert, groupOf, from, 1)
      if (next) go(next, next.start, true, live.current.shown)
      else pauseAll()
    }
    let frame = 0
    const tick = () => {
      frame = requestAnimationFrame(tick)
      const L = live.current
      if (L.busy || !L.shown) return
      const video = videos.current.get(L.shown)
      const g = groupOf(L.song)
      const camera = g.clips.find((c) => c.id === L.shown)
      if (!video || !camera || video.seeking) return
      const t = groupTime(camera, video.currentTime)
      L.time = t
      const now = performance.now()
      if (now - L.warmed > WARM_EVERY_MS) {
        L.warmed = now
        warm()
      }
      setTime((old) => (Math.abs(old - t) >= 0.2 ? t : old))
      if (t >= L.song.end - 0.05) return advance(L.song)
      if (!covers(camera, t) || video.ended) {
        const other = pickCamera(g, t, null)
        if (other && other.id !== camera.id) return void go(L.song, t, true, other.id)
        const next = nextFootage(g, t, L.song.end)
        if (next !== null) return void go(L.song, next, true)
        advance(L.song)
      }
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [playing, concert, go, groupOf, pauseAll, warm])

  const toggle = () => {
    if (playing) return pauseAll()
    go(live.current.song, live.current.time, true, live.current.shown)
  }

  const commitScrub = () => {
    const at = scrubbing.current
    if (at === null) return
    scrubbing.current = null
    setScrub(null)
    go(song, at, playing, shown)
  }

  const open = (s: Song) => {
    setNote(null)
    // The lineup is under the picture: bring the picture back into view.
    stage.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    const start = songStart(groupOf(s), s)
    if (start !== null) go(s, start, true, shown)
    else setNote('There is no footage of this song to play.')
  }

  const current = shown ? cameras.get(shown) : undefined
  const change = nextCamera(group, time, shown)
  const songsById = useMemo(() => new Map(concert.segments.map((s) => [s.id, s])), [concert])
  const artist = song.artist?.trim()

  return (
    <main className="page wrap rp-page">
      <p className="eyebrow">{concert.event.name}</p>
      <div className="rp-layout">
        <section className="rp-stage" aria-label="Player" ref={stage}>
          <div className="rp-now">
            <p className="rp-now-title">{songTitle(song)}</p>
            <p className="rp-dim">{artist || 'Unknown artist'}</p>
          </div>
          <div className="rp-screen" onClick={toggle}>
            {group.clips.map((c) => (
              <video
                key={c.id}
                ref={(el) => {
                  if (el) videos.current.set(c.id, el)
                  else videos.current.delete(c.id)
                }}
                className={c.id === shown ? 'rp-video is-on' : 'rp-video'}
                src={videoUrl(c.id)}
                playsInline
                preload="metadata"
              />
            ))}
            {!playing && (
              <button type="button" className="rp-big-play" aria-label="Play" onClick={(e) => { e.stopPropagation(); toggle() }}>
                ▶
              </button>
            )}
          </div>

          <div className="rp-transport">
            <button type="button" className="rp-btn" onClick={toggle} aria-label={playing ? 'Pause' : 'Play'}>
              {playing ? 'Pause' : 'Play'}
            </button>
            <span className="rp-time">
              {clock((scrub ?? time) - song.start)} / {clock(song.end - song.start)}
            </span>
            <input
              className="rp-range"
              type="range"
              aria-label="Position in this song"
              min={song.start}
              max={song.end}
              step={0.1}
              value={scrub ?? Math.min(Math.max(time, song.start), song.end)}
              onChange={(e) => {
                scrubbing.current = Number(e.target.value)
                setScrub(Number(e.target.value))
              }}
              onPointerUp={commitScrub}
              onTouchEnd={commitScrub}
              onKeyUp={commitScrub}
              onBlur={commitScrub}
            />
          </div>

          <div className="rp-pov">
            <button
              type="button"
              className="rp-btn rp-btn-hot"
              disabled={!change || change.id === shown}
              onClick={() => change && go(song, time, playing, change.id)}
            >
              Change POV
            </button>
            {current && group.clips.length > 1 && (
              <span className="rp-dim rp-pov-count">
                Camera {current.camera} of {group.clips.length}
              </span>
            )}
          </div>
          {note && <p className="rp-dim rp-pov-note" aria-live="polite">{note}</p>}
        </section>

        <section className="rp-lineup" aria-label="Lineup">
          <h2 className="rp-h">Lineup</h2>
          {concert.artists.map((a) => (
            <div key={a.name ?? 'unknown'} className="rp-artist">
              <h3 className="rp-artist-name">{a.name ?? 'Artist not identified'}</h3>
              <ol className="rp-songs">
                {a.songs.map((id, n) => {
                  const s = songsById.get(id)
                  if (!s) return null
                  return (
                    <li key={id}>
                      <button
                        type="button"
                        className="rp-song"
                        aria-current={s.id === song.id ? 'true' : undefined}
                        onClick={() => open(s)}
                      >
                        <span className="rp-song-n">{n + 1}</span>
                        <span className="rp-song-title">{songTitle(s)}</span>
                        <span className="rp-song-len">{clock(s.end - s.start)}</span>
                      </button>
                    </li>
                  )
                })}
              </ol>
            </div>
          ))}
        </section>
      </div>
    </main>
  )
}
