import { useEffect, useState } from 'react'

import { uploadInviteKey } from './upload/instagramInvite'
import { UploadPrivacy } from './upload/UploadPrivacy'

const token = new URLSearchParams(location.search).get('ig_token')

export function InstagramInvite() {
  const [username, setUsername] = useState('')
  const [status, setStatus] = useState(token ? 'Checking your invitation…' : 'Open the personal link in your Instagram messages.')

  const [eventCode, setEventCode] = useState(new URLSearchParams(location.search).get('event') ?? '')
  const [saving, setSaving] = useState(false)
  const [confirmed, setConfirmed] = useState(false)

  useEffect(() => {
    if (!token) return
    const controller = new AbortController()
    async function verify() {
      try {
        const response = await fetch('/api/instagram/invite/preview', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ token }),
          signal: controller.signal,
          cache: 'no-store',
        })
        if (response.status === 400) {
          setStatus('This link is invalid or has expired. Tag us in a new Story for another invitation.')
          return
        }
        if (!response.ok) throw new Error()
        const data = await response.json()
        if (typeof data.username !== 'string' || !data.username) throw new Error()
        setUsername(data.username)
        setStatus('Confirm to save your Instagram username in Set-to-Social.')
      } catch {
        if (!controller.signal.aborted) setStatus('We couldn’t verify your invitation. Refresh the page to try again.')
      }
    }
    void verify()
    return () => controller.abort()
  }, [])

  async function confirm() {
    setSaving(true)
    try {
      const response = await fetch('/api/instagram/invite/confirm', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token }),
      })
      if (response.status === 400) {
        setUsername('')
        setStatus('This invite has expired or is invalid. Tag us again for a new link.')
        return
      }
      if (!response.ok) throw new Error()
      const data = await response.json() as { username: string }
      setUsername(data.username)
      sessionStorage.setItem(uploadInviteKey, token!)
      setConfirmed(true)
      setStatus('Your Instagram username is registered.')
    } catch {
      setStatus('Your username could not be saved. Try confirming again.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <main className="invite">
      <strong>Set-to-Social</strong>
      <h1>{username ? 'Thanks for tagging us!' : 'Your Instagram invite'}</h1>
      <p role="status">{status}</p>
      {username && <label>Instagram username<input readOnly value={'@' + username} /></label>}
      {username && <UploadPrivacy />}
      {confirmed && <form onSubmit={event => {
        event.preventDefault()
        const code = eventCode.trim().replace(/^#/, '')
        if (/^[A-Za-z0-9_-]+$/.test(code)) location.assign('/e/' + encodeURIComponent(code))
      }}>
        <label>Event hashtag
          <input required pattern="#?[A-Za-z0-9_\-]+" value={eventCode}
            onChange={event => setEventCode(event.target.value)} />
        </label>
        <button type="submit">Continue to upload</button>
      </form>}
      {username && !confirmed && <button type="button" disabled={saving} onClick={() => void confirm()}>
        {saving ? 'Saving…' : 'Confirm'}
      </button>}
    </main>
  )
}
