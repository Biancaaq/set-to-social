import { useEffect, useState, type FormEvent } from 'react'
import { FirebaseError } from '@firebase/app'
import {
  GoogleAuthProvider, getAdditionalUserInfo, isSignInWithEmailLink, onIdTokenChanged,
  sendSignInLinkToEmail, signInWithEmailLink, signInWithPopup, signOut, type User,
} from '@firebase/auth'
import { getUploadAuth } from '../firebase'
import { Pill } from '../ui/Pill'
import { GoogleButton } from '../ui/GoogleButton'
import { uploadInviteKey } from './instagramInvite'
import { AudiencePreferences } from './AudiencePreferences'

type Pending = { email: string; invite: string | null; expires: number }
const pendingKey = () => 'settosocial.upload-email:' + location.pathname

function readPending(): Pending | null {
  try {
    const value = JSON.parse(localStorage.getItem(pendingKey()) || 'null') as Pending | null
    if (value && value.expires > Date.now() && typeof value.email === 'string') return value
    localStorage.removeItem(pendingKey())
  } catch { /* The browser may block storage. */ }
  return null
}

function clearPending() {
  try { localStorage.removeItem(pendingKey()) } catch { /* The browser may block storage. */ }
}

function message(error: unknown) {
  if (error instanceof FirebaseError) {
    if (error.code === 'auth/operation-not-allowed') return 'Email links are unavailable. Continue with Google or try again later.'
    if (error.code === 'auth/expired-action-code' || error.code === 'auth/invalid-action-code') {
      return 'This link is invalid or expired. Open the upload page again and request a new link.'
    }
    if (error.code === 'auth/invalid-email' || error.code === 'auth/user-mismatch') {
      return 'Enter the same email address you used to request the link.'
    }
    if (error.code === 'auth/popup-blocked' || error.code === 'auth/operation-not-supported-in-this-environment') {
      return 'Open this page in your regular browser and try again.'
    }
  }
  return 'Could not verify your email. Please try again.'
}

export function UploadEmail({ user, onUser, invite, onInvite, locked }: {
  user: User | null
  onUser: (user: User | null) => void
  invite: string | null
  onInvite: (invite: string) => void
  locked: boolean
}) {
  const [auth] = useState(getUploadAuth)
  const [returnLink, setReturnLink] = useState(() =>
    auth && isSignInWithEmailLink(auth, location.href) ? location.href : null,
  )
  const [email, setEmail] = useState(() => returnLink ? readPending()?.email ?? '' : '')
  const [busy, setBusy] = useState(false)
  const [ready, setReady] = useState(false)
  const [newAccount, setNewAccount] = useState<string | null>(null)
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    if (!auth) return
    return onIdTokenChanged(auth, account => {
      onUser(account?.emailVerified && account.email ? account : null)
      setReady(true)
    }, () => {
      onUser(null)
      setReady(true)
      setError('Email verification is temporarily unavailable.')
    })
  }, [auth, onUser])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!auth || busy) return
    const address = email.trim()
    setBusy(true)
    setError('')
    setStatus('')
    try {
      if (returnLink) {
        const pending = readPending()
        const result = await signInWithEmailLink(auth, address, returnLink)
        if (!result.user.emailVerified || !result.user.email) throw new Error('Unverified email')
        if (typeof pending?.invite === 'string' && pending.invite.length <= 2048 &&
            pending.email.toLowerCase() === result.user.email.toLowerCase()) {
          try { sessionStorage.setItem(uploadInviteKey, pending.invite) } catch { /* Storage is optional. */ }
          onInvite(pending.invite)
        }
        clearPending()
        history.replaceState(history.state, '', location.pathname + location.hash)
        setReturnLink(null)
        setNewAccount(getAdditionalUserInfo(result)?.isNewUser ? result.user.uid : null)
        onUser(result.user)
      } else {
        const url = new URL(location.pathname, location.origin)
        await sendSignInLinkToEmail(auth, address, { url: url.href, handleCodeInApp: true })
        try {
          localStorage.setItem(pendingKey(), JSON.stringify({
            email: address, invite, expires: Date.now() + 30 * 60_000,
          } satisfies Pending))
        } catch { /* The link can still be confirmed by re-entering the address. */ }
        setStatus('Check your inbox and open the verification link. If you started inside Instagram, open it in the same browser if possible.')
      }
    } catch (reason) {
      setError(message(reason))
    } finally {
      setBusy(false)
    }
  }

  async function google() {
    if (!auth || busy) return
    setBusy(true)
    setError('')
    setStatus('')
    try {
      const result = await signInWithPopup(auth, new GoogleAuthProvider())
      if (!result.user.emailVerified || !result.user.email) throw new Error('Unverified email')
      clearPending()
      setNewAccount(getAdditionalUserInfo(result)?.isNewUser ? result.user.uid : null)
      onUser(result.user)
    } catch (reason) {
      if (!(reason instanceof FirebaseError && reason.code === 'auth/popup-closed-by-user')) setError(message(reason))
    } finally {
      setBusy(false)
    }
  }

  async function changeEmail() {
    if (!auth) return
    try {
      const revoked = await fetch('/api/events/me/clips', { method: 'DELETE' })
      if (!revoked.ok) throw new Error('Could not end video session')
      await signOut(auth)
      onUser(null)
      setNewAccount(null)
      setEmail('')
      setStatus('')
      setError('')
    } catch (reason) { setError(message(reason)) }
  }

  if (!auth) return <p className="upload-error" role="alert">Email verification is temporarily unavailable.</p>

  if (user && !returnLink) return (
    <section className="upload-auth-confirmed" aria-label="Verified email">
      <p role="status"><span className="upload-verified-mark" aria-hidden="true">✓</span> Email verified: <strong>{user.email}</strong></p>
      <div><Pill size="sm" variant="ghost" disabled={locked} onClick={() => void changeEmail()}>Sign out</Pill></div>
      <AudiencePreferences key={user.uid + (newAccount === user.uid ? ':new' : '')}
        user={user} initiallyOpen={newAccount === user.uid} />
      {error && <p className="upload-error" role="alert">{error}</p>}
    </section>
  )

  return (
    <form className="upload-auth-form" onSubmit={submit} aria-label="Email verification">
      {!returnLink && <>
        <GoogleButton className="upload-auth-google" disabled={!ready || busy} onClick={() => void google()} />
        <p className="upload-auth-divider"><span>or use email</span></p>
      </>}
      <div className="upload-email-row">
        <label className="upload-field">{returnLink ? 'Confirm your email address' : 'Email address'}
          <input type="email" autoComplete="email" inputMode="email" required maxLength={254} value={email}
            placeholder="you@example.com" disabled={busy} onChange={event => setEmail(event.target.value)} />
        </label>
        <Pill type="submit" variant={returnLink ? 'primary' : 'ghost'} disabled={!ready || busy}>
          {returnLink ? 'Verify email' : 'Send verification link'}
        </Pill>
      </div>
      {status && <p className="upload-auth-note" role="status">{status}</p>}
      {error && <p className="upload-error" role="alert">{error}</p>}
    </form>
  )
}
