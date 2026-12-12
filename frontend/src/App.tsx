import { lazy, Suspense, useEffect, useState } from 'react'

const GoogleSignIn = lazy(() => import('./GoogleSignIn').then((module) => ({ default: module.GoogleSignIn })))
const googleConfigured = Boolean(
  import.meta.env.VITE_FIREBASE_API_KEY?.trim() && import.meta.env.VITE_FIREBASE_APP_ID?.trim(),
)

function App() {
  const [status, setStatus] = useState('checking...')

  useEffect(() => {
    fetch('/api/health')
      .then((res) => {
        if (!res.ok) throw new Error(res.statusText)
        return res.json()
      })
      .then((data: { status: string }) => setStatus(data.status))
      .catch(() => setStatus('unreachable'))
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
