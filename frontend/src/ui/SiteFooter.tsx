import { useEffect, useState } from 'react'
import { Link } from './router'
import './siteFooter.css'

/** Footer with the API status, which retries until the API answers. */
export function SiteFooter() {
  const [status, setStatus] = useState<'checking' | 'ok' | 'unreachable'>('checking')

  useEffect(() => {
    let timer: number | undefined
    let cancelled = false
    // The API usually starts after Vite, so keep trying until it answers.
    const check = () => {
      fetch('/api/health')
        .then((res) => {
          if (!res.ok) throw new Error(res.statusText)
          return res.json()
        })
        .then((data: { status: string }) => {
          if (!cancelled) setStatus(data.status === 'ok' ? 'ok' : 'unreachable')
        })
        .catch(() => {
          if (cancelled) return
          setStatus('unreachable')
          timer = window.setTimeout(check, 1000)
        })
    }
    check()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [])

  return (
    <footer className="site-footer wrap">
      <Link to="/" className="site-logo" aria-label="SetToSocial home">
        SET<span>TO</span>SOCIAL
      </Link>
      <nav aria-label="Footer">
        <Link to="/e/DemoFestMainStage">Upload clips</Link>
        <Link to="/w/demo">Wrapped</Link>
        <Link to="/staff/footage">Footage</Link>
        <Link to="/staff/review">Review</Link>
        <Link to="/staff">Organizer access</Link>
      </nav>
      <span className={`chip ${status === 'ok' ? '' : status === 'checking' ? 'chip-muted' : 'chip-coral'}`}>
        API {status === 'checking' ? 'checking…' : status}
      </span>
    </footer>
  )
}
