import { useEffect, useState } from 'react'

const token = new URLSearchParams(location.search).get('ig_token')

export function InstagramInvite() {
  const [username, setUsername] = useState('')
  const [status, setStatus] = useState(token ? 'Checking your invitation…' : 'Open the personal link in your Instagram messages.')

  useEffect(() => {
    if (!token) return
    const controller = new AbortController()
    async function verify() {
      try {
        const response = await fetch('/api/instagram/invite?' + new URLSearchParams({ token: token! }), {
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
        setStatus('We filled in the handle from your Story mention.')
      } catch {
        if (!controller.signal.aborted) setStatus('We couldn’t verify your invitation. Refresh the page to try again.')
      }
    }
    void verify()
    return () => controller.abort()
  }, [])

  return (
    <main className="invite">
      <strong>Set-to-Social</strong>
      <h1>{username ? 'Thanks for tagging us!' : 'Your Instagram invite'}</h1>
      <p role="status">{status}</p>
      {username && <label>Instagram username<input readOnly value={'@' + username} /></label>}
    </main>
  )
}
