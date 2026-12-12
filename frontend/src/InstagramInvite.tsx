import { useEffect, useState } from 'react'

import { uploadInviteKey } from './upload/instagramInvite'
import { UploadPrivacy } from './upload/UploadPrivacy'
import './InstagramInvite.css'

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
        setStatus('Confirm your username to carry it over to your upload.')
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
      setStatus('Enter your event hashtag to open the upload page.')
    } catch {
      setStatus('Your username could not be saved. Try confirming again.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <main className="story-invite">
      <header className="story-invite__header">
        <a className="display" href="/" aria-label="Set to Social home">SET<span>TO</span>SOCIAL</a>
      </header>
      <section className="story-invite__card" aria-labelledby="story-invite-title">
        <span className="story-invite__kicker eyebrow">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="1.8" aria-hidden="true">
            <rect x="3" y="3" width="18" height="18" rx="5" />
            <circle cx="12" cy="12" r="4" />
            <circle cx="17.5" cy="6.5" r="1" fill="currentColor" stroke="none" />
          </svg>
          Instagram Story invite
        </span>
        <h1 className="display" id="story-invite-title">
          {confirmed ? 'Find your event' : username ? 'Thanks for the tag' : 'Your Story invite'}
        </h1>
        <p className="story-invite__status" role="status">{status}</p>
        {username && (
          <dl className="story-invite__profile">
            <dt>Instagram username</dt>
            <dd>@{username}</dd>
          </dl>
        )}
        {confirmed && <form className="story-invite__form" onSubmit={event => {
          event.preventDefault()
          const code = eventCode.trim().replace(/^#/, '')
          if (/^[A-Za-z0-9_-]+$/.test(code)) location.assign('/e/' + encodeURIComponent(code))
        }}>
          <label htmlFor="story-invite-event">Event hashtag</label>
          <input id="story-invite-event" required pattern={String.raw`#?[A-Za-z0-9_\-]+`} value={eventCode}
            placeholder="#YourEvent" autoCapitalize="none" spellCheck={false}
            onChange={event => setEventCode(event.target.value)} />
          <button className="pill pill-primary" type="submit">Continue to upload</button>
        </form>}
        {username && !confirmed && (
          <button className="pill pill-primary" type="button" disabled={saving} onClick={() => void confirm()}>
            {saving ? 'Confirming…' : 'Confirm username'}
          </button>
        )}
        {username && <UploadPrivacy />}
      </section>
    </main>
  )
}
