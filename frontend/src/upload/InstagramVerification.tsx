import { useState } from 'react'

type Challenge = { phrase: string; key: string }

export function InstagramVerification({ username, onVerified }: {
  username: string
  onVerified: (token: string) => void
}) {
  const [challenge, setChallenge] = useState<Challenge>()
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const validUsername = /^@?[A-Za-z0-9._]{1,30}$/.test(username.trim())

  async function send() {
    setBusy(true)
    setError('')
    try {
      const response = await fetch('/api/instagram/verification/' + (challenge ? 'confirm' : 'start'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(challenge ? { key: challenge.key, code } : { username: username.trim() }),
      })
      const data = await response.json().catch(() => null)
      if (!response.ok) {
        throw new Error(typeof data?.detail === 'string' ? data.detail : 'Instagram verification is temporarily unavailable. Try again later.')
      }
      if (challenge && typeof data?.token === 'string' && data.token) {
        onVerified(data.token)
      } else if (!challenge && typeof data?.phrase === 'string' && typeof data?.key === 'string') {
        setChallenge({ phrase: data.phrase, key: data.key })
      } else {
        throw new Error('Instagram verification is temporarily unavailable. Try again later.')
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Instagram verification is unavailable.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="upload-verification">
      {challenge ? <>
        <p>Send this exact message from @{username.trim().replace(/^@/, '')} to <a href="https://ig.me/m/set_to_social" target="_blank" rel="noreferrer">@set_to_social</a>. Then enter the six-digit reply here within 10 minutes.</p>
        <p><code>{challenge.phrase}</code></p>
        <button type="button" onClick={() => {
          void navigator.clipboard.writeText(challenge.phrase).catch(() => setError('Select and copy the message above.'))
        }}>Copy message</button>
        <label>Verification code
          <input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code}
            onChange={event => setCode(event.target.value)} />
        </label>
        <button type="button" disabled={busy || !/^[0-9]{6}$/.test(code)} onClick={() => void send()}>
          {busy ? 'Checking…' : 'Confirm code'}
        </button>
        <button type="button" disabled={busy} onClick={() => {
          setChallenge(undefined)
          setCode('')
          setError('')
        }}>Start over</button>
      </> : <button type="button" disabled={!validUsername || busy} onClick={() => void send()}>
        {busy ? 'Preparing…' : 'Verify via Instagram DM'}
      </button>}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
