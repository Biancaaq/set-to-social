import { useEffect, useState } from 'react'
import UploadPage from './upload/UploadPage'

// The fan upload page is /e/<hashtag>, the link behind each event's QR code.
const uploadMatch = window.location.pathname.match(/^\/e\/([^/]+)\/?$/)

function App() {
  if (uploadMatch) return <UploadPage hashtag={decodeURIComponent(uploadMatch[1])} />
  return <Home />
}

function Home() {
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
      <p>
        <a href="/e/UntoldMainStage">Demo upload page</a>
      </p>
    </main>
  )
}

export default App
