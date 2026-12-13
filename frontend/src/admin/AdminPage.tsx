import { type FormEvent, useCallback, useEffect, useState } from 'react'
import { Link } from '../ui/router'
import { onIdTokenChanged } from '@firebase/auth'
import { GoogleSignIn } from '../GoogleSignIn'
import { auth } from '../firebase'
import { localDev } from '../localDev'
import * as api from './api'
import type { Clip, Dashboard, EventName, Video } from './api'
import Review, { type View } from './Review'
import { activeJobs, describeDraft, failedJobs, isBusy, preparationText } from '../staff/pipeline'
import { deleteReference, getStatus, uploadReference } from '../sync/api'
import './AdminPage.css'

const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')

export default function AdminPage() {
  const [session, setSession] = useState<api.StaffSession | null>(null)
  const [events, setEvents] = useState<EventName[]>([])
  const [hashtag, setHashtag] = useState('')
  const [ready, setReady] = useState(false)
  // True when the session came from the local app, not from a Google account.
  const [local, setLocal] = useState(false)
  const [error, setError] = useState('')
  const [revision, retry] = useState(0)

  useEffect(() => {
    // A local session needs no Google account, so ask for one first. Any failure
    // (the production API answers 401 or 404) leaves the Google flow as it always was.
    const lifetime = new AbortController()
    let pending: AbortController | undefined
    let probe: 'pending' | 'ok' | 'failed' = localDev ? 'pending' : 'failed'
    let localSession: { staff: api.StaffSession; found: EventName[] } | null = null
    let noAccount = !auth
    let taken = false // a Google account is signing in, and wins over the local session

    const enter = (staff: api.StaffSession, found: EventName[], viaGoogle: boolean) => {
      setSession(staff)
      setLocal(!viaGoogle)
      setEvents(found)
      setHashtag((previous) => found.some((candidate) => previous === candidate.hashtag)
        ? previous : found[0]?.hashtag ?? '')
      setError('')
      setReady(true)
    }
    const signedOut = () => {
      setSession(null)
      setReady(true)
      setError('')
    }
    const fallBack = () => {
      if (taken) return
      if (localSession) enter(localSession.staff, localSession.found, false)
      else if (probe === 'failed' && noAccount) signedOut()
    }

    const internal = (staff: api.StaffSession) => staff.role === 'owner' || staff.role === 'admin'
    if (localDev) void api.getSession(lifetime.signal).then(async (staff) => {
      const found = internal(staff) ? await api.getEvents(lifetime.signal) : []
      if (lifetime.signal.aborted) return
      probe = 'ok'
      localSession = { staff, found }
      fallBack()
    }).catch(() => {
      if (lifetime.signal.aborted) return
      probe = 'failed'
      fallBack()
    })

    if (!localDev && !auth) signedOut()

    const unsub = auth ? onIdTokenChanged(auth, (account) => {
      pending?.abort()
      if (!account) {
        taken = false
        noAccount = true
        setError('')
        fallBack()
        return
      }
      taken = true
      noAccount = false
      const check = new AbortController()
      pending = check
      void account.getIdToken().then((token) => api.startSession(token, check.signal)).then(async (staff) => {
        if (check.signal.aborted) return
        const found = internal(staff) ? await api.getEvents(check.signal) : []
        if (check.signal.aborted) return
        enter(staff, found, true)
      }).catch((e: unknown) => {
        if (check.signal.aborted) return
        if (localSession) return enter(localSession.staff, localSession.found, false)
        setSession(null)
        setReady(true)
        setError(message(e))
      })
    }) : undefined
    return () => { lifetime.abort(); pending?.abort(); unsub?.() }
  }, [revision])

  const showSignIn = useCallback(() => {
    setSession(null)
    retry((v) => v + 1)
  }, [])

  async function endSession() {
    try {
      await api.signOutOrganizer()
      setSession(null)
    } catch (e) { setError(message(e)) }
  }

  if (!session) return (
    <main className="admin admin-signin">
      <header className="admin-login-heading">
        <p className="eyebrow">Set to Social · Staff</p>
        <h1 className="display">Live dashboard</h1>
      </header>
      <div className="admin-login-card">
        {ready ? <GoogleSignIn /> : <p role="status">Checking your account…</p>}
        {error && <p role="alert">{error} <button type="button" onClick={showSignIn}>Try again</button></p>}
      </div>
    </main>
  )

  const internal = session.role === 'owner' || session.role === 'admin'
  return (
    <main className="admin">
      <header className="admin-header">
        <h1>{internal ? 'Admin dashboard' : 'Live dashboard'}</h1>
        <span className="admin-muted">{session.role === 'owner' ? 'Owner' : session.can_edit ? 'Admin' : 'Read-only'}</span>
        {events.length > 1 && (
          <select aria-label="Event" value={hashtag} onChange={(e) => setHashtag(e.target.value)}>
            {events.map((event) => <option key={event.hashtag} value={event.hashtag}>{event.name}</option>)}
          </select>
        )}
        {internal && <Link to="/staff/uploads" className="pill pill-ghost pill-sm">All uploads</Link>}
        {!local && <button type="button" onClick={() => void endSession()}>Sign out</button>}
      </header>
      {error && <p role="alert">{error}</p>}
      {session.can_manage_access && <p><Link to="/staff/access">Manage project access</Link></p>}
      {internal ? (
        hashtag
          ? <EventDashboard key={hashtag} hashtag={hashtag} onSignedOut={showSignIn} canEdit={session.can_edit} />
          : <p>There are no events yet.</p>
      ) : <LiveOverview onSignedOut={showSignIn} />}
    </main>
  )
}

function LiveOverview({ onSignedOut }: { onSignedOut: () => void }) {
  const [events, setEvents] = useState<api.LiveEvent[] | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    let timer: number | undefined
    const refresh = () => {
      void api.getOverview(controller.signal).then(({ events: current }) => {
        if (!controller.signal.aborted) { setEvents(current); setError('') }
      }).catch((e: unknown) => {
        if (controller.signal.aborted) return
        if (e instanceof api.AdminError && e.status === 401) onSignedOut()
        else setError(message(e))
      }).finally(() => {
        if (!controller.signal.aborted) timer = window.setTimeout(refresh, 10000)
      })
    }
    refresh()
    return () => { controller.abort(); window.clearTimeout(timer) }
  }, [onSignedOut])
  return (
    <section className="admin-card">
      <h2>Live event activity</h2>
      <p className="admin-muted">Read-only. Footage and contributor details are not public.</p>
      {error && <p role="alert">{error}</p>}
      {events === null && !error && <p>Loading…</p>}
      {events?.length === 0 && <p>No events are open right now.</p>}
      {events?.map((event) => (
        <article key={event.hashtag}>
          <h3>{event.name}</h3>
          <p>Clips received: {event.received} · Finished edits: {event.ready}</p>
        </article>
      ))}
    </section>
  )
}

function EventDashboard({ hashtag, onSignedOut, canEdit }: { hashtag: string; onSignedOut: () => void; canEdit: boolean }) {
  const [data, setData] = useState<Dashboard | null>(null)
  const [error, setError] = useState('')
  const [asking, setAsking] = useState(false)
  // Bumped to fetch again right away, after asking for something.
  const [version, setVersion] = useState(0)
  // The draft staff are choosing the segments of.
  const [open, setOpen] = useState<{ id: number; view: View } | null>(null)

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
          timer = window.setTimeout(poll, isBusy(next) ? 2000 : 5000)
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

  function ask(action: Promise<unknown>) {
    setAsking(true)
    action
      .catch((e: unknown) => setError(message(e)))
      .finally(() => {
        setAsking(false)
        setVersion((v) => v + 1)
      })
  }

  const openDraft = (id: number) => setOpen({ id, view: 'manual' })
  const status = preparationText(data)

  return (
    <>
      {error && <p role="alert">{error}</p>}
      {!data.worker.running && (
        <p className="admin-warning" role="alert">
          The background worker isn't running, so new uploads, drafts and videos are waiting.
        </p>
      )}

      <section className="admin-card" aria-labelledby="final-clip">
        <h2 id="final-clip">Final clips</h2>
        {activeJobs(data).map((job) => (
          <p key={job.id} role="status">
            {job.stage ?? 'Waiting to start'}… This can take a few minutes.
          </p>
        ))}
        {failedJobs(data).map((job) => (
          <div key={job.id}>
            <p role="alert">{job.error}</p>
            {canEdit && (
              <p className="admin-actions">
                {job.can_retry && (
                  <button type="button" disabled={asking} onClick={() => ask(api.retrySelection(job.id).then(() => openDraft(job.id)))}>
                    Choose again
                  </button>
                )}
                <button type="button" disabled={asking} onClick={() => ask(api.cancelReview(job.id))}>
                  Discard
                </button>
              </p>
            )}
          </div>
        ))}
        {data.videos.map((video) => (
          <FinalClip
            key={video.id}
            video={video}
            onReopen={canEdit && video.can_reopen ? () => ask(api.reopenVideo(video.id).then(({ id }) => openDraft(id))) : undefined}
          />
        ))}
        {data.videos.length === 0 && <div className="admin-empty">No clip has been created yet.</div>}

        {!data.sync_available && (
          <p className="admin-warning">
            Audio sync isn't added yet: every clip is placed at the start of the music, so the
            camera angles won't line up in time.
          </p>
        )}
      </section>

      {canEdit && (
        <section className="admin-card" aria-labelledby="drafts">
          <h2 id="drafts">Drafts</h2>
          {status && <p role="status">{status}</p>}
          {data.drafts.length === 0 && !status && (
            <p className="admin-muted">{data.blocked ?? 'There are no drafts now. New footage brings new ones.'}</p>
          )}
          {data.drafts.map((draft, i) => (
            <div key={draft.id} className="admin-actions">
              <span>
                <strong>Draft {i + 1}</strong> <span className="admin-muted">{describeDraft(draft)}</span>
              </span>
              <button type="button" onClick={() => setOpen({ id: draft.id, view: 'mix' })}>
                Swipe
              </button>
              <button type="button" onClick={() => setOpen({ id: draft.id, view: 'manual' })}>
                Pick from a list
              </button>
              <button type="button" className="admin-primary" disabled={asking} onClick={() => ask(api.finishSelection(draft.id))}>
                Render
              </button>
            </div>
          ))}
        </section>
      )}

      {canEdit && <SoundboardCard hashtag={hashtag} />}
      {canEdit && !localDev && <WrappedSchedule hashtag={hashtag} />}

      {canEdit && open && data.drafts.some((draft) => draft.id === open.id) && (
        <Review
          key={`${open.id}-${open.view}`}
          renderId={open.id}
          initialView={open.view}
          onFinished={() => {
            setOpen(null)
            setVersion((v) => v + 1)
          }}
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

function WrappedSchedule({ hashtag }: { hashtag: string }) {
  const [endsAt, setEndsAt] = useState('')
  const [timezone, setTimezone] = useState(() => Intl.DateTimeFormat().resolvedOptions().timeZone)
  const [cutoff, setCutoff] = useState('')
  const [saved, setSaved] = useState<number | null>(null)
  const [published, setPublished] = useState(false)
  const [recognitionEnabled, setRecognitionEnabled] = useState<boolean | null>(null)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    void api.getWrappedSchedule(hashtag, controller.signal).then(status => {
      if (controller.signal.aborted) return
      setSaved(status.cutoff)
      setPublished(status.published)
      setRecognitionEnabled(status.recognition_enabled)
    }).catch(e => {
      if (!controller.signal.aborted) setError(message(e))
    }).finally(() => {
      if (!controller.signal.aborted) setBusy(false)
    })
    return () => controller.abort()
  }, [hashtag])

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const result = await api.setWrappedSchedule(hashtag, endsAt, timezone, cutoff)
      setSaved(Date.parse(result.cutoff) / 1000)
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }

  return <section className="admin-card" aria-labelledby="wrapped-schedule">
    <h2 id="wrapped-schedule">Festival Wrapped</h2>
    {recognitionEnabled === false && <p className="admin-warning">Configure ACRCloud on the backend to start recognizing music.</p>}
    {saved !== null && <p role="status">
      {published ? 'Highlights published. ' : ''}
      Upload cutoff <time dateTime={new Date(saved * 1000).toISOString()}>
        {new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(saved * 1000)}
      </time> in your local time.
    </p>}
    {error && <p role="alert">{error}</p>}
    {!published && <form className="wrapped-schedule-fields" onSubmit={save}>
      <label>Event ends <input type="datetime-local" value={endsAt} onChange={e => setEndsAt(e.target.value)} required /></label>
      <label>Event time zone <input value={timezone} onChange={e => setTimezone(e.target.value)} required placeholder="Europe/Bucharest" /></label>
      <label>Upload cutoff <input type="datetime-local" value={cutoff} onChange={e => setCutoff(e.target.value)} /></label>
      <p className="admin-muted">Leave the cutoff empty to use noon the day after the event.</p>
      <button type="submit" disabled={busy}>{saved === null ? 'Schedule festival highlights' : 'Update cutoff'}</button>
    </form>}
  </section>
}

function FinalClip({ video, onReopen }: { video: Video; onReopen?: () => void }) {
  return (
    <div className="admin-final">
      <video src={api.videoUrl(video.id)} controls playsInline preload="metadata" />
      <div>
        <p className="admin-muted">
          {Math.round(video.seconds)} s · {video.mood} · made{' '}
          {new Date(video.created_at).toLocaleString()}
        </p>
        <p className="admin-caption">{video.caption}</p>
        <a href={`${api.videoUrl(video.id)}?download=true`}>Download MP4</a>
        {onReopen && (
          <p>
            <button type="button" onClick={onReopen}>
              Change the picks
            </button>
          </p>
        )}
      </div>
    </div>
  )
}

/** The soundboard recording (spec I-7): the clean sound every clip is matched to. */
function SoundboardCard({ hashtag }: { hashtag: string }) {
  const [has, setHas] = useState<boolean | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    getStatus(hashtag)
      .then((s) => !cancelled && setHas(s.has_reference))
      .catch((e: unknown) => !cancelled && setError(message(e)))
    return () => {
      cancelled = true
    }
  }, [hashtag])

  function change(action: Promise<void>, now: boolean) {
    setBusy(true)
    setError('')
    action
      .then(() => setHas(now))
      .catch((e: unknown) => setError(message(e)))
      .finally(() => setBusy(false))
  }

  return (
    <section className="admin-card" aria-labelledby="soundboard">
      <h2 id="soundboard">Soundboard recording</h2>
      {error && <p role="alert">{error}</p>}
      {has ? (
        <p>
          A recording is added. New drafts and the sync use it as the music.{' '}
          <button type="button" disabled={busy} onClick={() => change(deleteReference(hashtag), false)}>
            Remove it
          </button>
        </p>
      ) : (
        <>
          <p className="admin-muted">
            Recommended, not required. Without it, the longest clip's sound is the music and clips are matched
            to each other. Adding one syncs and prepares the drafts again.
          </p>
          <input
            type="file"
            aria-label="Soundboard recording"
            accept="audio/*,video/*,.wav,.flac,.mp3,.m4a,.aac"
            disabled={busy || has === null}
            onChange={(e) => {
              const file = e.target.files?.[0]
              if (file) change(uploadReference(hashtag, file), true)
            }}
          />
          {busy && <p role="status">Uploading…</p>}
        </>
      )}
    </section>
  )
}

const STATUS: Record<string, string> = {
  uploading: 'Uploading',
  uploaded: 'Waiting to be processed',
  compressing: 'Processing',
  compressed: 'Ready',
  synced: 'On the timeline',
  unsynced: 'Ready',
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
        <span className="admin-used">In the latest clip: {clip.used_seconds.toFixed(1)} s</span>
      )}
      {clip.failure_reason && <span role="alert">{clip.failure_reason}</span>}
    </li>
  )
}
