import { useCallback, useEffect, useRef, useState } from 'react'
import Arena from './Arena'
import { paris, parisSources } from './paris'
import { Pill, PillLink } from '../ui/Pill'
import { getConcert, NotFound, videoUrl, type Concert, type Group, type Song } from './api'
import {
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
  if (hashtag === paris.event.hashtag) return <Player concert={paris} />
  return <RemoteReplay key={hashtag} hashtag={hashtag} />
}

function RemoteReplay({ hashtag }: { hashtag: string }) {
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
  const [note, setNote] = useState<string | null>(null)
  const [request, setRequest] = useState<Request | null>(null)

  const videos = useRef(new Map<string, HTMLVideoElement>())
  const live = useRef<Live>({ n: 0, time: first.start, playing: false, shown: null, busy: false, song: first, warmed: 0 })
  const finishedShow = useRef(false)
  const [overview, setOverview] = useState(true)
  const markers = useRef<HTMLDivElement>(null)
  const [muted, setMuted] = useState(true)
  const silent = useRef(true)
  const toggleSound = () => {
    silent.current = !silent.current
    setMuted(silent.current)
    const active = live.current.shown
    const video = active && videos.current.get(active)
    if (video) video.muted = silent.current
  }

  const groupOf = useCallback(
    (s: Song): Group => concert.groups.find((g) => g.id === s.group) as Group,
    [concert],
  )
  const group = groupOf(song)
  const views = group.clips
  const index = Math.max(0, views.findIndex(c => c.id === (request?.cam ?? shown)))
  const following = neighbour(concert, groupOf, song, 1)
  const upcoming = following && groupOf(following)
  const nextView = upcoming && following && upcoming !== group
    ? pickCamera(upcoming, following.start, upcoming.clips[index]?.id)
    : null

  // Keep the next track's opening frame ready in the same keyed video element.
  useEffect(() => {
    if (!nextView || !following) return
    const video = videos.current.get(nextView.id)
    if (!video) return
    const prime = () => { video.currentTime = Math.max(0, localTime(nextView, following.start)) }
    if (video.readyState) prime()
    else video.addEventListener('loadedmetadata', prime, { once: true })
    return () => video.removeEventListener('loadedmetadata', prime)
  }, [following, nextView])

  /** Moves to `at` in `target`, on `prefer` if it is filming there, else on the surest camera. */
  const go = useCallback(
    (target: Song, at: number, play: boolean, prefer?: string | null) => {
      const g = groupOf(target)
      let when = Math.min(Math.max(at, target.start), target.end)
      const source = groupOf(live.current.song)
      const slot = source.clips.findIndex(c => c.id === prefer)
      let cam = pickCamera(g, when, source === g ? prefer : g.clips[slot]?.id)
      if (!cam) {
        const next = nextFootage(g, when, target.end)
        if (next === null) return false
        when = next + 0.02
        cam = pickCamera(g, when, prefer)
        if (!cam) return false
        setNote('No camera was filming for a moment, so the replay skipped ahead.')
      }
      if (target.group !== live.current.song.group) videos.current.forEach(video => video.pause())
      finishedShow.current = false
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
    if (live.current.busy) {
      const n = ++live.current.n
      setRequest(previous => previous && { ...previous, n, play: false })
    }
    live.current.playing = false
    setPlaying(false)
    videos.current.forEach((v) => v.pause())
  }, [])

  // Paris has at most four local clips. Keep those decoders in sync for
  // instant cuts. Remote concerts only buffer the next available angle.
  const warm = useCallback(() => {
    const L = live.current
    if (L.busy || !L.shown) return
    const g = groupOf(L.song)
    const local = concert === paris
    const targets = local ? g.clips : [nextCamera(g, L.time, L.shown)]
    for (const c of targets) {
      if (!c || c.id === L.shown || !covers(c, L.time)) continue
      const video = videos.current.get(c.id)
      if (!video) continue
      video.muted = true
      video.preload = 'auto'
      const want = Math.max(0, localTime(c, L.time))
      if (Math.abs(video.currentTime - want) > (local ? 0.12 : WARM_DRIFT_S) && !video.seeking) {
        video.currentTime = want
      }
      if (local && L.playing && video.paused) video.play().catch(() => {})
    }
  }, [groupOf, concert])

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
      videos.current.forEach((v, id) => {
        if (id !== request.cam) {
          if (!request.play || concert !== paris) v.pause()
          v.muted = true
        }
      })
      video.muted = silent.current
      L.shown = request.cam
      L.busy = false
      setShown(request.cam)
      if (!request.play || !L.playing) video.pause()
      else if (video.paused) video.play().catch(() => {
        if (L.n === request.n) pauseAll()
      })
      warm()
    }
    const timer = window.setTimeout(finish, READY_TIMEOUT_MS)
    const afterSeek = () => {
      if (L.n !== request.n) return
      if (!request.play || (!video.paused && video.readyState >= 2)) return finish()
      video.addEventListener('playing', finish, { once: true })
      video.play().catch(() => {
        if (L.n !== request.n) return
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
      const tolerance = request.play && !video.paused ? 0.15 : 0.05
      if (video.readyState >= 2 && Math.abs(video.currentTime - target) < tolerance) return afterSeek()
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
  }, [request, concert, warm, pauseAll])

  // Muted autoplay also works before the first user gesture.
  useEffect(() => {
    const start = songStart(groupOf(first), first)
    if (start !== null) go(first, start, true, concert === paris ? groupOf(first).clips[1]?.id : null)
  }, [first, go, groupOf, concert])

  // While playing, follow the camera on screen and move on when it runs out.
  useEffect(() => {
    if (!playing) return
    const advance = (from: Song) => {
      // Songs nobody filmed are passed over.
      const next = neighbour(concert, groupOf, from, 1)
      if (next) go(next, next.start, true, live.current.shown)
      else {
        pauseAll()
        finishedShow.current = true
      }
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
    if (finishedShow.current) {
      finishedShow.current = false
      go(first, first.start, true)
    } else go(live.current.song, live.current.time, true, live.current.shown)
  }

  const open = (s: Song) => {
    setNote(null)
    const start = songStart(groupOf(s), s)
    if (start !== null) go(s, start, true, shown)
    else setNote('There is no footage of this song to play.')
  }

  const selectCamera = (id: string) => {
    setOverview(false)
    if (request?.cam === id) return
    const active = views.find(c => c.id === shown)
    const source = active && videos.current.get(active.id)
    const at = active && source && !live.current.busy ? groupTime(active, source.currentTime) : live.current.time
    go(song, at, playing, id)
  }

  return (
    <main className="rp-immersive">
      <section className="rp-stage" aria-label="Player">
        <div className="rp-now">
          <PillLink variant="ghost" className="rp-exit" to="/events" aria-label="All concerts">←</PillLink>
          <div className="rp-heading">
            <p className="eyebrow">{concert.event.name} · {song.artist || 'Unknown artist'}</p>
            <h1 className="rp-now-title">{songTitle(song)}</h1>
          </div>
          <label className="pill pill-ghost rp-skip">
            Skip to track
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
              <path d="M3 6l5 5 5-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            </svg>
            <select aria-label="Skip to track" value={song.id}
              onChange={e => open(concert.segments[e.target.selectedIndex])}>
              {concert.segments.map((s, i) => (
                <option key={s.id} value={s.id}>{i + 1}. {songTitle(s)} · {s.artist}</option>
              ))}
            </select>
          </label>
        </div>
        <div className="rp-screen">
          {(nextView ? [...views, nextView] : views).map((c) => (
            <video
              key={c.id}
              ref={(el) => {
                if (el) videos.current.set(c.id, el)
                else videos.current.delete(c.id)
              }}
              className={c.id === shown ? 'rp-video is-on' : 'rp-video'}
              src={parisSources.get(c.id) ?? videoUrl(c.id)}
              playsInline
              preload={c === nextView ? 'auto' : 'metadata'}
            />
          ))}
          <Arena videos={videos} shown={shown} position={overview ? null : index} markers={markers} count={views.length} />
          <div ref={markers} className={overview ? 'rp-dots is-map' : 'rp-dots'} role="group" aria-label="Camera views">
            {views.map((c) => {
              const available = covers(c, time)
              const label = `Camera ${c.camera}${available ? '' : ' · No footage here'}`
              return (
                <button key={c.camera} type="button" className="rp-dot"
                  disabled={!available} title={label} aria-label={label}
                  aria-pressed={shown === c.id} onClick={() => selectCamera(c.id)}>
                  {c.camera}
                </button>
              )
            })}
          </div>
        </div>
        <div className="rp-transport">
          <Pill onClick={toggle} aria-label={playing ? 'Pause' : 'Play'}>
            <span aria-hidden="true">{playing ? 'Ⅱ' : '▶'}</span>{playing ? 'Pause' : 'Play'}
          </Pill>
          <Pill variant="ghost" className="rp-sound" onClick={toggleSound} aria-label={muted ? 'Unmute' : 'Mute'}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <path d="M3 9h4l5-4v14l-5-4H3z" />
              <path d={muted ? 'M16 9l6 6m0-6-6 6' : 'M16 8q4 4 0 8m3-11q7 7 0 14'} />
            </svg>
          </Pill>
          <Pill variant="ghost" aria-pressed={overview} onClick={() => setOverview(!overview)}>
            {overview ? 'Crowd POV' : 'Overview'}
          </Pill>
        </div>
        <p className="rp-dim rp-hint" aria-live="polite">
          {note || `Camera ${views[index]?.camera} of ${views.length} · Select a dot to switch views`}
        </p>
      </section>
    </main>
  )
}
