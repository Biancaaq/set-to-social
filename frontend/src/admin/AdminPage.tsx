import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import * as api from './api'
import type { Clip, Dashboard, EventName, Mode, Video } from './api'
import Review from './Review'
import './AdminPage.css'

const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')

export default function AdminPage() {
  const [events, setEvents] = useState<EventName[] | null>(null)
  const [hashtag, setHashtag] = useState('')
  const [signedOut, setSignedOut] = useState(false)
  // Sign-in is off unless the server has a key: only then is there something to sign out of.
  const [signInUsed, setSignInUsed] = useState(false)
  const [error, setError] = useState('')

  const showSignIn = useCallback(() => {
    setSignedOut(true)
    setSignInUsed(true)
  }, [])

  const load = useCallback(() => {
    api
      .getEvents()
      .then((found) => {
        setEvents(found)
        setHashtag(found[0]?.hashtag ?? '')
        setSignedOut(false)
        setError('')
      })
      .catch((e: unknown) => {
        if (e instanceof api.AdminError && e.status === 401) showSignIn()
        else setError(message(e))
      })
  }, [showSignIn])

  useEffect(load, [load])

  if (signedOut) return <SignIn onSignedIn={load} />

  return (
    <main className="admin">
      <header className="admin-header">
        <h1>Admin dashboard</h1>
        {events && events.length > 1 && (
          <select aria-label="Event" value={hashtag} onChange={(e) => setHashtag(e.target.value)}>
            {events.map((event) => (
              <option key={event.hashtag} value={event.hashtag}>
                {event.name}
              </option>
            ))}
          </select>
        )}
        {signInUsed && (
          <button
            type="button"
            onClick={() => {
              void api.logout().then(() => {
                setEvents(null)
                setSignedOut(true)
              })
            }}
          >
            Sign out
          </button>
        )}
      </header>
      {error && (
        <p role="alert">
          {error}{' '}
          <button type="button" onClick={load}>
            Try again
          </button>
        </p>
      )}
      {hashtag ? (
        <EventDashboard key={hashtag} hashtag={hashtag} onSignedOut={showSignIn} />
      ) : (
        !error && <p>{events ? 'There are no events yet.' : 'Loading…'}</p>
      )}
    </main>
  )
}

function SignIn({ onSignedIn }: { onSignedIn: () => void }) {
  const [key, setKey] = useState('')
  const [error, setError] = useState('')

  function submit(e: FormEvent) {
    e.preventDefault()
    api
      .login(key)
      .then(onSignedIn)
      .catch((reason: unknown) => setError(message(reason)))
  }

  return (
    <main className="admin admin-signin">
      <h1>Admin dashboard</h1>
      <form className="admin-card" onSubmit={submit}>
        <label>
          Admin key
          <input type="password" value={key} onChange={(e) => setKey(e.target.value)} required />
        </label>
        <p className="admin-muted">
          The value of <code>SETTOSOCIAL_ADMIN_KEY</code> on the server.
        </p>
        <button type="submit" className="admin-primary">
          Sign in
        </button>
        {error && <p role="alert">{error}</p>}
      </form>
    </main>
  )
}

function EventDashboard({ hashtag, onSignedOut }: { hashtag: string; onSignedOut: () => void }) {
  const [data, setData] = useState<Dashboard | null>(null)
  const [error, setError] = useState('')
  const [asking, setAsking] = useState(false)
  // Bumped to fetch again right away, after asking for a video.
  const [version, setVersion] = useState(0)

  useEffect(() => {
    let timer: number | undefined
    let cancelled = false

    // Keeps asking, so new uploads and the video's progress show up on their own.
    const poll = () => {
      api
        .getDashboard(hashtag)
        .then((next) => {
          if (cancelled) return
          setData(next)
          setError('')
          const busy = next.job?.status === 'queued' || next.job?.status === 'running'
          timer = window.setTimeout(poll, busy ? 2000 : 5000)
        })
        .catch((e: unknown) => {
          if (cancelled) return
          if (e instanceof api.AdminError && e.status === 401) return onSignedOut()
          setError(message(e))
          timer = window.setTimeout(poll, 5000)
        })
    }
    poll()

    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [hashtag, version, onSignedOut])

  if (!data) return <p role={error ? 'alert' : undefined}>{error || 'Loading…'}</p>

  const busy = data.job?.status === 'queued' || data.job?.status === 'running'

  function reopen(id: number) {
    setAsking(true)
    api
      .retrySelection(id)
      .catch((e: unknown) => setError(message(e)))
      .finally(() => {
        setAsking(false)
        setVersion((v) => v + 1)
      })
  }

  function create(mode: Mode) {
    setAsking(true)
    api
      .requestVideo(hashtag, mode)
      .catch((e: unknown) => setError(message(e)))
      .finally(() => {
        setAsking(false)
        setVersion((v) => v + 1)
      })
  }

  return (
    <>
      {error && <p role="alert">{error}</p>}

      <section className="admin-card" aria-labelledby="final-clip">
        <h2 id="final-clip">Final clip</h2>
        {data.video ? (
          <FinalClip video={data.video} />
        ) : (
          <div className="admin-empty">No clip has been created yet.</div>
        )}

        {!data.sync_available && (
          <p className="admin-warning">
            Audio sync isn't added yet: every clip is placed at the start of the music, so the
            camera angles won't line up in time.
          </p>
        )}
        {busy && (
          <p role="status">
            {data.job?.stage ?? 'Waiting to start'}… This can take a few minutes.
          </p>
        )}
        {data.job?.status === 'failed' && <p role="alert">{data.job.error}</p>}
        {data.job?.status === 'failed' && data.job.can_retry && (
          <p>
            <button type="button" onClick={() => reopen(data.job!.id)} disabled={asking}>
              Choose again
            </button>{' '}
            <span className="admin-muted">Your segment choices were kept.</span>
          </p>
        )}

        <div className="admin-actions">
          <button
            type="button"
            className="admin-primary"
            onClick={() => create('auto')}
            disabled={asking || data.blocked !== null}
          >
            {data.video ? 'Create a new clip' : 'Create clip'}
          </button>
          <button type="button" onClick={() => create('manual')} disabled={asking || data.blocked !== null}>
            Choose the segments
          </button>
          <button type="button" onClick={() => create('mix')} disabled={asking || data.blocked !== null}>
            Mix: swipe through segments
          </button>
          {data.blocked && !busy && <span className="admin-muted">{data.blocked}</span>}
        </div>
        <p className="admin-muted">
          Automatic picks every camera for you. The other two find more segments than the video needs,
          and you choose which ones go in, from a list or by swiping through them.
          {data.job?.status === 'review' && ' Starting a new clip drops the segments you are choosing from.'}
        </p>
      </section>

      {data.job?.status === 'review' && (
        <Review
          key={data.job.id}
          renderId={data.job.id}
          initialMode={data.job.mode}
          onFinished={() => setVersion((v) => v + 1)}
        />
      )}

      <section aria-labelledby="all-clips">
        <h2 id="all-clips">
          Uploaded clips <span className="admin-muted">({data.clips.length})</span>
        </h2>
        {data.clips.length === 0 ? (
          <p className="admin-muted">
            Nothing yet. Fans upload at <a href={`/e/${data.event.hashtag}`}>/e/{data.event.hashtag}</a>.
          </p>
        ) : (
          <ul className="admin-clips">
            {data.clips.map((clip) => (
              <ClipCard key={clip.id} clip={clip} />
            ))}
          </ul>
        )}
      </section>
    </>
  )
}

function FinalClip({ video }: { video: Video }) {
  return (
    <div className="admin-final">
      <video key={video.id} src={api.videoUrl(video.id)} controls playsInline preload="metadata" />
      <div>
        <p className="admin-muted">
          {Math.round(video.seconds)} s · {video.mood} · made{' '}
          {new Date(video.created_at).toLocaleString()}
        </p>
        <p className="admin-caption">{video.caption}</p>
        <a href={`${api.videoUrl(video.id)}?download=true`}>Download MP4</a>
      </div>
    </div>
  )
}

const STATUS: Record<string, string> = {
  uploading: 'Uploading',
  uploaded: 'Waiting to be processed',
  compressing: 'Processing',
  compressed: 'Ready',
  failed: 'Failed',
}

function ClipCard({ clip }: { clip: Clip }) {
  return (
    <li className="admin-card">
      {clip.has_preview ? (
        <video src={api.previewUrl(clip.id)} controls playsInline preload="metadata" />
      ) : (
        <div className="admin-empty">No preview yet</div>
      )}
      <strong title={clip.name}>{clip.name}</strong>
      <span className="admin-muted">
        {clip.from} · {(clip.size / 1024 ** 2).toFixed(1)} MB
        {clip.duration_s !== null && ` · ${Math.round(clip.duration_s)} s`}
      </span>
      <span className="admin-muted">{new Date(clip.created_at).toLocaleString()}</span>
      <span className={`admin-status admin-status-${clip.status}`}>
        {STATUS[clip.status] ?? clip.status}
      </span>
      {clip.used_seconds !== null && (
        <span className="admin-used">In the final clip: {clip.used_seconds.toFixed(1)} s</span>
      )}
      {clip.failure_reason && <span role="alert">{clip.failure_reason}</span>}
    </li>
  )
}
