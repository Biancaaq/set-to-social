import { lazy, Suspense, useEffect, useState } from 'react'

const GoogleSignIn = lazy(() => import('./GoogleSignIn').then((module) => ({ default: module.GoogleSignIn })))
const googleConfigured = Boolean(
  import.meta.env.VITE_FIREBASE_API_KEY?.trim() && import.meta.env.VITE_FIREBASE_APP_ID?.trim(),
)

function App() {
  const [status, setStatus] = useState('checking...')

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
          if (!cancelled) setStatus(data.status)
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
    <main>
      <h1>set-to-social</h1>
      <p>API: {status}</p>
      {googleConfigured ? (
        <Suspense fallback={<p>Loading organizer sign-in…</p>}>
          <GoogleSignIn />
        </Suspense>
      ) : (
        <section aria-label="Organizer sign-in">
          <h2>Organizer access</h2>
          <button type="button" disabled>Continue with Google</button>
          <p>Google sign-in is not configured in this environment.</p>
        </section>
      )}
    </main>
  )
}

export default App
