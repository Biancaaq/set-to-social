import { onAuthStateChanged, type User } from '@firebase/auth'
import { startSession } from '../admin/api'
import { auth } from '../firebase'
import { useEffect, useState } from 'react'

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

export function InstagramStaff() {
  const [overview, setOverview] = useState<Overview>()
  const [message, setMessage] = useState('')
  const [status, setStatus] = useState('')
  const [saving, setSaving] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [user, setUser] = useState<User | null>(null)

  useEffect(() => {
    if (!auth) return
    return onAuthStateChanged(auth, next => {
      setOverview(undefined)
      setMessage('')
      setUser(next)
    })
  }, [])

  useEffect(() => {
    if (!user) return
    const account = user
    const controller = new AbortController()
    async function load() {
      setStatus('Loading Instagram mentionsâ€¦')
      try {
        const token = await account.getIdToken()
        if (controller.signal.aborted) return
        const staff = await startSession(token, controller.signal)
        if (controller.signal.aborted) return
        if (staff.role !== 'owner' && staff.role !== 'admin') {
          setStatus('Instagram mentions are available to staff.')
          return
        }
        const response = await fetch(endpoint, { signal: controller.signal, cache: 'no-store' })
        if (response.status === 401 || response.status === 403) {
          setOverview(undefined)
          setMessage('')
          setStatus('Sign in as staff, then refresh Instagram mentions.')
          return
        }
        if (!response.ok) throw new Error()
        const data = await response.json() as Overview
        setOverview(data)
        setMessage(data.message)
        setStatus('')
      } catch {
        if (!controller.signal.aborted) {
          setOverview(undefined)
          setMessage('')
          setStatus('Could not load Instagram mentions.')
        }
      }
    }
    void load()
    return () => controller.abort()
  }, [refresh, user])

  async function save() {
    setSaving(true)
    try {
      const response = await fetch(endpoint, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message }),
      })
      if (!response.ok) throw new Error()
      const data = await response.json() as { message: string }
      setMessage(data.message)
      setStatus('Saved. Future replies will use this message.')
    } catch {
      setStatus('Could not save the reply. Check your staff access and try again.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="card instagram-staff" aria-labelledby="instagram-staff-title">
      <h2 className="display display-m" id="instagram-staff-title">Instagram mentions</h2>
      <button type="button" disabled={saving} onClick={() => setRefresh(value => value + 1)}>Refresh</button>
      {(!user || status) && <p role="status">{user ? status : 'Sign in as staff to see Instagram mentions.'}</p>}
      {overview && <>
        {overview.participants.length > 0 ? (
          <ul>
            {overview.participants.map(participant => (
              <li key={participant.igsid}>
                @{participant.username} {participant.registered_at ? 'Â· Registered' : 'Â· Awaiting confirmation'}
              </li>
            ))}
          </ul>
        ) : <p>No Story mentions recorded yet.</p>}
        <form onSubmit={event => { event.preventDefault(); void save() }}>
          <label htmlFor="instagram-reply">Automatic reply</label>
          <textarea id="instagram-reply" value={message} maxLength={500}
            readOnly={!overview.can_edit} disabled={saving}
            onChange={event => setMessage(event.target.value)} />
          <p>Every reply includes the recipientâ€™s signed invitation link.</p>
          {overview.can_edit && <button type="submit" disabled={saving || !message.trim()}>
            {saving ? 'Savingâ€¦' : 'Save reply'}
          </button>}
        </form>
      </>}
    </section>
  )
}
