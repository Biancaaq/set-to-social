import { useEffect, useState } from 'react'
import { FirebaseError } from '@firebase/app'
import { GoogleAuthProvider, onAuthStateChanged, signInWithPopup } from '@firebase/auth'
import type { User } from '@firebase/auth'
import { auth } from './firebase'
import { signOutOrganizer } from './admin/api'
import { GoogleButton } from './ui/GoogleButton'
import { Pill } from './ui/Pill'

function authMessage(error: unknown) {
  if (error instanceof FirebaseError) {
    switch (error.code) {
      case 'auth/popup-blocked':
        return 'Allow pop-ups for this site and try again.'
      case 'auth/unauthorized-domain':
        return 'This address is not authorized in Firebase yet.'
      case 'auth/operation-not-allowed':
        return 'Google sign-in is not enabled for this project yet.'
    }
  }
  return 'Could not complete the request. Please try again.'
}

export function GoogleSignIn() {
  const [user, setUser] = useState<User | null>(null)
  const [ready, setReady] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!auth) return
    return onAuthStateChanged(auth, (next) => {
      setUser(next)
      setReady(true)
    })
  }, [])

  async function toggleSession() {
    if (!auth || busy) return
    setBusy(true)
    setError('')
    try {
      if (user) await signOutOrganizer()
      else await signInWithPopup(auth, new GoogleAuthProvider())
    } catch (reason) {
      if (!(reason instanceof FirebaseError) || reason.code !== 'auth/popup-closed-by-user') {
        setError(authMessage(reason))
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="organizer-signin" aria-label="Organizer sign-in">
      <h2>Organizer access</h2>
      <p>Sign in to your account. Fans verify their email separately on the upload page.</p>
      {user && <p>Signed in as {user.displayName || user.email || 'Google user'}.</p>}
      {user
        ? <Pill variant="ghost" onClick={toggleSession} disabled={busy}>{busy ? 'Please wait…' : 'Sign out'}</Pill>
        : <GoogleButton onClick={toggleSession} disabled={!auth || !ready} busy={busy} />}
      {!auth && <p>Google sign-in is not configured in this environment.</p>}
      {error && <p role="alert">{error}</p>}
    </section>
  )
}
