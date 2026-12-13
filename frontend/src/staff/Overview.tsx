import { useContext, useEffect, useState } from 'react'
import { getOverview, type LiveEvent } from '../admin/api'
import { GoogleSignIn } from '../GoogleSignIn'
import { StaffAccessContext } from './staffAccessContext'
import { StaffShell } from './StaffShell'

export default function Overview() {
  const access = useContext(StaffAccessContext)
  const signedIn = access.kind === 'signed-in'
  const [events, setEvents] = useState<LiveEvent[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!signedIn) return
    const controller = new AbortController()
    let timer: number
    const refresh = () => {
      void getOverview(controller.signal).then(({ events: current }) => {
        if (!controller.signal.aborted) { setEvents(current); setError('') }
      }).catch((e: unknown) => {
        if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Could not load live activity.')
      }).finally(() => {
        if (!controller.signal.aborted) timer = window.setTimeout(refresh, 10000)
      })
    }
    refresh()
    return () => { controller.abort(); window.clearTimeout(timer) }
  }, [signedIn])

  return <StaffShell title="Live overview" intro="Upload and finished video counts for open events." scope="project">
    {access.kind === 'loading' && <p role="status">Checking your account…</p>}
    {access.kind !== 'loading' && !signedIn && (
      <div className="card gate">
        {access.kind === 'error' && <p role="alert">{access.message}</p>}
        <GoogleSignIn />
      </div>
    )}
    {signedIn && <>
      {error && <p role="alert">{error}</p>}
      {events === null && !error && <p role="status">Loading events…</p>}
      {events?.length === 0 && <p>No events are open right now.</p>}
      <div className="staff-overview-list">
        {events?.map(event => (
          <article className="card step-note" key={event.hashtag}>
            <h2 className="display display-m">{event.name}</h2>
            <p className="muted">{event.received} clips received · {event.ready} finished edits</p>
          </article>
        ))}
      </div>
    </>}
  </StaffShell>
}
