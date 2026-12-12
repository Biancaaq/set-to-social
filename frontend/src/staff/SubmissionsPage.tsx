import { useContext, useEffect, useState } from 'react'
import { GoogleSignIn } from '../GoogleSignIn'
import { Pill } from '../ui/Pill'
import { StaffShell } from './StaffShell'
import { canViewSubmissions, StaffAccessContext } from './staffAccessContext'

type Participant = {
  igsid: string
  username: string
  registered_at: string | null
}

type Overview = {
  participants: Participant[]
  message: string
  can_edit: boolean
}

const endpoint = '/api/admin/instagram'

export default function SubmissionsPage() {
  const access = useContext(StaffAccessContext)
  return (
    <StaffShell title="Submissions" intro="Track Instagram Story mentions and see who has confirmed their invitation." demo={false}>
      {access.kind === 'loading' && <p role="status">Checking your Google account.</p>}
      {access.kind === 'error' && <section className="card submission-card">
        <p role="alert">{access.message}</p><GoogleSignIn />
      </section>}
      {access.kind === 'signed-out' && <section className="card submission-card">
        <p className="muted">Sign in as staff to view submissions.</p><GoogleSignIn />
      </section>}
      {access.kind === 'signed-in' && (canViewSubmissions(access)
        ? <InstagramSubmissions key={access.session.email + ':' + access.session.role} />
        : <section className="card submission-card"><p>Submissions are available to staff admins and owners.</p></section>)}
    </StaffShell>
  )
}

function InstagramSubmissions() {
  const [overview, setOverview] = useState<Overview>()
  const [message, setMessage] = useState('')
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [loading, setLoading] = useState(true)
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const response = await fetch(endpoint, { signal: controller.signal, cache: 'no-store' })
        if (response.status === 401 || response.status === 403) {
          throw new Error('Sign in as staff, then refresh submissions.')
        }
        if (!response.ok) throw new Error('Could not load Instagram mentions.')
        const data = await response.json() as Overview
        if (controller.signal.aborted) return
        setOverview(data)
        setMessage(data.message)
      } catch (reason) {
        if (controller.signal.aborted) return
        setOverview(undefined)
        setMessage('')
        setError(reason instanceof Error ? reason.message : 'Could not load Instagram mentions.')
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    void load()
    return () => controller.abort()
  }, [revision])

  function refresh() {
    setLoading(true)
    setNotice('')
    setError('')
    setRevision(value => value + 1)
  }

  async function save() {
    if (!overview?.can_edit || !message.trim() || saving || loading) return
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const response = await fetch(endpoint, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message }),
      })
      if (!response.ok) throw new Error()
      const data = await response.json() as { message: string }
      setMessage(data.message)
      setOverview(current => current && { ...current, message: data.message })
      setNotice('Saved. Future replies will use this message.')
    } catch {
      setError('Could not save the reply. Check your staff access and try again.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <section className="card submission-card" aria-labelledby="submission-mentions">
        <header className="submission-card-head">
          <h2 className="display display-m" id="submission-mentions">Instagram mentions</h2>
          <Pill variant="ghost" size="sm" disabled={saving || loading} onClick={refresh}>Refresh</Pill>
        </header>
        {loading && <p className="muted" role="status">Loading Instagram mentions...</p>}
        {error && !overview && <p role="alert">{error}</p>}
        {overview?.participants.length === 0 && <p className="muted">No Story mentions recorded yet.</p>}
        {overview && overview.participants.length > 0 && (
          <ul className="submission-list">
            {overview.participants.map(participant => (
              <li key={participant.igsid}>
                <span>{participant.username ? '@' + participant.username : 'Instagram participant'}</span>
                <span className={participant.registered_at ? 'submission-status is-registered' : 'submission-status'}>
                  {participant.registered_at ? 'Registered' : 'Awaiting confirmation'}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
      {overview && (
        <section className="card submission-card" aria-labelledby="submission-automatic-reply">
          <h2 className="display display-m" id="submission-automatic-reply">Automatic reply</h2>
          <form className="submission-form" onSubmit={event => { event.preventDefault(); void save() }}>
            <label htmlFor="instagram-reply">Reply message</label>
            <textarea id="instagram-reply" value={message} maxLength={500}
              aria-describedby="instagram-reply-help" readOnly={!overview.can_edit}
              disabled={saving || loading} onChange={event => setMessage(event.target.value)} />
            <p className="muted" id="instagram-reply-help">Every reply includes the recipient's signed invitation link.</p>
            {overview.can_edit
              ? <Pill type="submit" disabled={saving || loading || !message.trim() || message.trim() === overview.message}>
                  {saving ? 'Saving...' : 'Save reply'}
                </Pill>
              : <p className="muted">Only project owners can edit this message.</p>}
            {error && <p role="alert">{error}</p>}
            {notice && <p role="status">{notice}</p>}
          </form>
        </section>
      )}
    </>
  )
}
