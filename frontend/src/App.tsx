import { useEffect, useState } from 'react'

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
    </main>
  )
}

export default App
